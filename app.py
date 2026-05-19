import os
import sys
sys.stdout.reconfigure(encoding='utf-8')

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from data_processor import merge_data, save_uploaded_file, replace_gdb, EXCEL_PATH

app = Flask(__name__, static_folder='static', static_url_path='')
CORS(app)

_geo_json_cache = None


def get_geo_json():
    global _geo_json_cache
    _geo_json_cache = merge_data()
    return _geo_json_cache


@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/api/projects')
def api_projects():
    data = get_geo_json()
    return jsonify(data)


@app.route('/api/upload/excel', methods=['POST'])
def upload_excel():
    global _geo_json_cache
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': '未选择文件'}), 400
    file = request.files['file']
    if not file.filename.endswith(('.xlsx', '.xls')):
        return jsonify({'success': False, 'error': '仅支持 .xlsx / .xls 格式'}), 400
    try:
        filepath = save_uploaded_file(file, '批后监管系统.xlsx')
        import shutil
        shutil.copy2(filepath, EXCEL_PATH)
        _geo_json_cache = None
        data = get_geo_json()
        return jsonify({
            'success': True,
            'message': 'Excel 数据已更新',
            'meta': data.get('metadata', {}),
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/upload/gdb', methods=['POST'])
def upload_gdb():
    global _geo_json_cache
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': '未选择文件'}), 400
    file = request.files['file']
    if not file.filename.endswith('.zip'):
        return jsonify({'success': False, 'error': '请上传 .zip 压缩包（包含 .gdb 目录）'}), 400
    try:
        filepath = save_uploaded_file(file, 'gdb_upload.zip')
        success = replace_gdb(filepath)
        if not success:
            return jsonify({'success': False, 'error': '压缩包中未找到 .gdb 目录'}), 400
        _geo_json_cache = None
        data = get_geo_json()
        return jsonify({
            'success': True,
            'message': 'GDB 数据已更新',
            'meta': data.get('metadata', {}),
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/refresh', methods=['POST'])
def refresh_data():
    global _geo_json_cache
    _geo_json_cache = None
    data = get_geo_json()
    return jsonify({'success': True, 'meta': data.get('metadata', {})})


if __name__ == '__main__':
    print('=== 批后监管 Web 系统 ===')
    data = get_geo_json()
    meta = data.get('metadata', {})
    print(f'项目总数: {meta.get("total", 0)}')
    print(f'有空间位置: {meta.get("with_geometry", 0)}')
    print(f'仅表格数据: {meta.get("without_geometry", 0)}')
    print('访问地址: http://localhost:5000')
    app.run(host='0.0.0.0', port=5000, debug=True)
