# -*- coding: utf-8 -*-
"""
ATC见习记录本审核系统 - 服务端
Python Flask backend with archive extraction support (ZIP/RAR/7z/TAR)
"""
import os, sys, json, uuid, shutil, tempfile, zipfile, tarfile, time
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory

# 尝试导入7z和rar支持
try:
    import py7zr
    HAS_7Z = True
except ImportError:
    HAS_7Z = False

try:
    import rarfile
    HAS_RAR = True
except ImportError:
    HAS_RAR = False

try:
    import patool
    HAS_PATOOl = True
except ImportError:
    HAS_PATOOl = False

app = Flask(__name__, static_folder='public', static_url_path='')
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024  # 200MB

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
RECORDS_FILE = os.path.join(DATA_DIR, 'records.json')
ADMIN_PWD = 'atc2026'

os.makedirs(DATA_DIR, exist_ok=True)

# ============ 数据持久化 ============
def load_records():
    if os.path.exists(RECORDS_FILE):
        try:
            with open(RECORDS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return []
    return []

def save_records(records):
    with open(RECORDS_FILE, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

# ============ 路由 ============
@app.route('/')
def index():
    return send_from_directory('public', 'index.html')

@app.route('/api/health')
def health():
    return jsonify({'status': 'ok', 'timestamp': datetime.now().isoformat()})

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json(force=True)
    pwd = data.get('password', '')
    return jsonify({'success': pwd == ADMIN_PWD})

@app.route('/api/records')
def get_records():
    records = load_records()
    tab = request.args.get('tab', '')
    keyword = request.args.get('keyword', '').lower()
    type_val = request.args.get('type', '')
    date_val = request.args.get('date', '')

    if tab == 'fail':
        records = [r for r in records if not r.get('isComplete', False) and r.get('ocrQuality') != 'poor']
    elif tab == 'pass':
        records = [r for r in records if r.get('isComplete', False)]
    elif tab == 'review':
        records = [r for r in records if r.get('ocrQuality') == 'poor']

    if keyword:
        records = [r for r in records if keyword in (r.get('studentName') or '').lower() or keyword in (r.get('fileName') or '').lower()]
    if type_val:
        records = [r for r in records if r.get('tableType') == type_val]
    if date_val:
        records = [r for r in records if r.get('uploadDate') == date_val]

    records.sort(key=lambda r: r.get('uploadTime', ''), reverse=True)
    return jsonify(records)

@app.route('/api/records/save', methods=['POST'])
def save_record():
    data = request.get_json(force=True)
    record = data.get('record', {})
    records = load_records()
    # 更新或追加
    found = False
    for i, r in enumerate(records):
        if r.get('id') == record.get('id'):
            records[i] = record
            found = True
            break
    if not found:
        records.append(record)
    save_records(records)
    return jsonify({'success': True})

@app.route('/api/records/batch-save', methods=['POST'])
def batch_save():
    data = request.get_json(force=True)
    new_records = data.get('records', [])
    records = load_records()
    existing_ids = {r.get('id') for r in records}
    for nr in new_records:
        if nr.get('id') in existing_ids:
            for i, r in enumerate(records):
                if r.get('id') == nr.get('id'):
                    records[i] = nr
                    break
        else:
            records.append(nr)
            existing_ids.add(nr.get('id'))
    save_records(records)
    return jsonify({'success': True})

@app.route('/api/records/<record_id>', methods=['DELETE'])
def delete_record(record_id):
    records = load_records()
    records = [r for r in records if r.get('id') != record_id]
    save_records(records)
    return jsonify({'success': True})

@app.route('/api/records/batch-delete', methods=['POST'])
def batch_delete():
    data = request.get_json(force=True)
    ids = data.get('ids', [])
    records = load_records()
    records = [r for r in records if r.get('id') not in ids]
    save_records(records)
    return jsonify({'success': True})

@app.route('/api/records/clear', methods=['POST'])
def clear_records():
    save_records([])
    return jsonify({'success': True})

# ============ 文件上传与解压 ============
import base64

IMAGE_EXTS = {'.jpg', '.jpeg', '.png'}
ARCHIVE_EXTS = {'.zip', '.rar', '.7z', '.tar', '.gz', '.tgz', '.bz2', '.xz'}

def extract_archive(filepath, dest_dir):
    """解压压缩包到目标目录，返回(成功数, 错误列表)"""
    ext = os.path.splitext(filepath)[1].lower()
    errors = []
    count = 0

    try:
        if ext == '.zip':
            with zipfile.ZipFile(filepath, 'r') as zf:
                zf.extractall(dest_dir)
                count = len([f for f in zf.namelist() if os.path.splitext(f)[1].lower() in IMAGE_EXTS])

        elif ext == '.rar':
            if HAS_RAR:
                rf = rarfile.RarFile(filepath)
                rf.extractall(dest_dir)
                count = len([f for f in rf.namelist() if os.path.splitext(f)[1].lower() in IMAGE_EXTS])
            elif HAS_PATOOl:
                patool.extract_archive(filepath, outdir=dest_dir)
                count = -1  # 需要后续扫描
            else:
                errors.append('RAR解压：缺少rarfile模块')

        elif ext == '.7z':
            if HAS_7Z:
                with py7zr.SevenZipFile(filepath, 'r') as sz:
                    sz.extractall(dest_dir)
                    count = -1
            elif HAS_PATOOl:
                patool.extract_archive(filepath, outdir=dest_dir)
                count = -1
            else:
                errors.append('7z解压：缺少py7zr模块')

        elif ext in ('.tar', '.gz', '.tgz', '.bz2', '.xz'):
            with tarfile.open(filepath, 'r:*') as tf:
                tf.extractall(dest_dir)
                count = -1

        else:
            errors.append(f'不支持的格式: {ext}')

    except Exception as e:
        errors.append(f'解压失败: {str(e)}')

    # 如果count=-1，扫描目标目录统计图片数
    if count == -1:
        count = 0
        for root, dirs, files in os.walk(dest_dir):
            for f in files:
                if os.path.splitext(f)[1].lower() in IMAGE_EXTS:
                    count += 1

    return count, errors

def collect_images(directory):
    """递归收集目录下所有图片文件"""
    images = []
    for root, dirs, files in os.walk(directory):
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext in IMAGE_EXTS:
                fpath = os.path.join(root, f)
                rel_path = os.path.relpath(fpath, directory)
                images.append((fpath, rel_path))
    return images

@app.route('/api/upload', methods=['POST'])
def upload_files():
    if 'files' not in request.files:
        return jsonify({'error': '没有上传文件'}), 400

    files = request.files.getlist('files')
    result_images = []
    result_errors = []

    tmp_base = tempfile.mkdtemp(prefix='atc_upload_')

    try:
        for f in files:
            if not f.filename:
                continue

            fname = f.filename
            ext = os.path.splitext(fname)[1].lower()

            if ext in IMAGE_EXTS:
                # 直接是图片
                data = f.read()
                b64 = base64.b64encode(data).decode('utf-8')
                mime = 'image/jpeg' if ext in ('.jpg', '.jpeg') else 'image/png'
                result_images.append({
                    'name': fname,
                    'dataUrl': f'data:{mime};base64,{b64}'
                })

            elif ext in ARCHIVE_EXTS:
                # 压缩包：保存后解压
                archive_path = os.path.join(tmp_base, fname)
                f.save(archive_path)

                extract_dir = os.path.join(tmp_base, 'extracted_' + os.path.splitext(fname)[0])
                os.makedirs(extract_dir, exist_ok=True)

                count, errs = extract_archive(archive_path, extract_dir)
                result_errors.extend(errs)

                if errs and count == 0:
                    continue

                images = collect_images(extract_dir)
                if not images:
                    result_errors.append(f'{fname} 中未找到图片文件')
                    continue

                for img_path, rel_name in images:
                    with open(img_path, 'rb') as img_f:
                        data = img_f.read()
                    b64 = base64.b64encode(data).decode('utf-8')
                    img_ext = os.path.splitext(img_path)[1].lower()
                    mime = 'image/jpeg' if img_ext in ('.jpg', '.jpeg') else 'image/png'
                    result_images.append({
                        'name': rel_name,
                        'dataUrl': f'data:{mime};base64,{b64}'
                    })
            else:
                result_errors.append(f'不支持的格式：{fname}')

    finally:
        # 清理临时文件
        try:
            shutil.rmtree(tmp_base, ignore_errors=True)
        except:
            pass

    return jsonify({
        'images': result_images,
        'errors': result_errors
    })

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 3000))
    print(f'ATC审核系统服务端启动: http://localhost:{port}')
    print(f'数据存储: {RECORDS_FILE}')
    print(f'7z支持: {HAS_7Z}, RAR支持: {HAS_RAR}, patool: {HAS_PATOOl}')
    app.run(host='0.0.0.0', port=port, debug=False)
