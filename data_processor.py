import pandas as pd
import fiona
from pyproj import Transformer
import os
import json
import re
import shutil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GDB_PATH = os.path.join(BASE_DIR, 'GG监管.gdb')
EXCEL_PATH = os.path.join(BASE_DIR, '批后监管系统.xlsx')
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')

# CGCS2000 EPSG:4549 → WGS84 EPSG:4326
_transformer = Transformer.from_crs('EPSG:4549', 'EPSG:4326', always_xy=True)


def reverse_geojson(geo):
    """Reverse coordinate order in GeoJSON geometry from (x,y) to (y,x) for Leaflet."""
    if geo['type'] == 'Point':
        x, y = geo['coordinates']
        geo['coordinates'] = [y, x]
    elif geo['type'] == 'MultiPoint':
        geo['coordinates'] = [[y, x] for x, y in geo['coordinates']]
    elif geo['type'] == 'LineString':
        geo['coordinates'] = [[y, x] for x, y in geo['coordinates']]
    elif geo['type'] == 'MultiLineString':
        geo['coordinates'] = [[[y, x] for x, y in line] for line in geo['coordinates']]
    elif geo['type'] == 'Polygon':
        geo['coordinates'] = [[[y, x] for x, y in ring] for ring in geo['coordinates']]
    elif geo['type'] == 'MultiPolygon':
        geo['coordinates'] = [[[[y, x] for x, y in ring] for ring in poly] for poly in geo['coordinates']]
    elif geo['type'] == 'GeometryCollection':
        for g in geo['geometries']:
            reverse_geojson(g)
    return geo


def compute_centroid(geometry):
    """Compute centroid of a Fiona geometry dict. Returns (x, y) in the original CRS."""
    geom_type = geometry['type']
    coords = geometry['coordinates']

    if geom_type == 'Point':
        return coords
    elif geom_type == 'MultiPoint':
        xs = [p[0] for p in coords]
        ys = [p[1] for p in coords]
        return [sum(xs) / len(xs), sum(ys) / len(ys)]
    elif geom_type == 'Polygon':
        ring = coords[0]
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return [sum(xs) / len(xs), sum(ys) / len(ys)]
    elif geom_type == 'MultiPolygon':
        all_x, all_y, count = 0, 0, 0
        for poly in coords:
            ring = poly[0]
            for p in ring:
                all_x += p[0]
                all_y += p[1]
                count += 1
        return [all_x / count, all_y / count]
    else:
        xs, ys = [], []
        for ring in coords[0]:
            for p in ring:
                xs.append(p[0])
                ys.append(p[1])
        return [sum(xs) / len(xs), sum(ys) / len(ys)] if xs else [0, 0]


def read_gdb(gdb_path=None):
    """Read GDB layers and return list of {permit_no, centroid_wgs84, geom_wgs84}."""
    if gdb_path is None:
        gdb_path = GDB_PATH
    if not os.path.exists(gdb_path):
        return []

    layers = fiona.listlayers(gdb_path)
    results = []
    for layer_name in layers:
        try:
            with fiona.open(gdb_path, layer=layer_name) as src:
                for feat in src:
                    centroid_xy = compute_centroid(feat['geometry'])
                    lon, lat = _transformer.transform(centroid_xy[0], centroid_xy[1])
                    results.append({
                        'permit_no': layer_name,
                        'lat': lat,
                        'lng': lon,
                    })
        except Exception:
            pass
    return results


def read_excel(excel_path=None):
    """Read Excel and return list of row dicts with parsed permit numbers."""
    if excel_path is None:
        excel_path = EXCEL_PATH
    if not os.path.exists(excel_path):
        return []

    df = pd.read_excel(excel_path)
    rows = []
    for _, row_df in df.iterrows():
        row = {}
        for col in df.columns:
            val = row_df[col]
            if pd.isna(val):
                row[col] = ''
            elif isinstance(val, pd.Timestamp):
                row[col] = val.strftime('%Y-%m-%d')
            else:
                row[col] = str(val).strip()
        permit_text = row.get('工程规划许可证编号（新用地）', '')
        permits = re.split(r'\s+', permit_text) if permit_text else []
        permits = [p for p in permits if p]
        row['_permits'] = permits
        rows.append(row)
    return rows


def get_progress_color(status):
    """Return color based on construction progress."""
    s = str(status).strip()
    if '竣工' in s or '基本完工' in s:
        return '#2ecc71'
    elif '建设中' in s or '在建' in s:
        return '#3498db'
    elif '未开工' in s:
        return '#e74c3c'
    else:
        return '#f39c12'


def merge_data(excel_path=None, gdb_path=None):
    """Merge GDB spatial data with Excel progress data. Returns GeoJSON FeatureCollection."""
    gdb_data = read_gdb(gdb_path)
    excel_data = read_excel(excel_path)

    gdb_by_permit = {item['permit_no']: item for item in gdb_data}

    features = []
    matched_excel_indices = set()

    for gdb_item in gdb_data:
        permit = gdb_item['permit_no']
        matched_row = None
        for idx, excel_row in enumerate(excel_data):
            if permit in excel_row['_permits']:
                matched_row = excel_row
                matched_excel_indices.add(idx)
                break

        props = {
            'permit_no': permit,
            'color': '#95a5a6',
        }
        if matched_row:
            props.update({
                'serial': matched_row.get('序号', ''),
                'permit_no_display': matched_row.get('工程规划许可证编号（新用地）', permit),
                'company': matched_row.get('建设单位', ''),
                'project_name': matched_row.get('项目名称', ''),
                'schedule': matched_row.get('约定开竣工时间', ''),
                'progress': matched_row.get('工程建设情况', ''),
                'service_date': matched_row.get('服务日期', ''),
                'service_record': matched_row.get('服务记录', ''),
                'color': get_progress_color(matched_row.get('工程建设情况', '')),
            })
        else:
            props.update({
                'serial': '',
                'permit_no_display': permit,
                'company': '(未关联)',
                'project_name': '',
                'schedule': '',
                'progress': '',
                'service_date': '',
                'service_record': '',
            })

        features.append({
            'type': 'Feature',
            'geometry': {
                'type': 'Point',
                'coordinates': [gdb_item['lng'], gdb_item['lat']],
            },
            'properties': props,
        })

    for idx, excel_row in enumerate(excel_data):
        if idx not in matched_excel_indices and excel_row['_permits']:
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [0, 0],
                },
                'properties': {
                    'permit_no': excel_row['_permits'][0] if excel_row['_permits'] else '',
                    'permit_no_display': excel_row.get('工程规划许可证编号（新用地）', ''),
                    'serial': excel_row.get('序号', ''),
                    'company': excel_row.get('建设单位', ''),
                    'project_name': excel_row.get('项目名称', ''),
                    'schedule': excel_row.get('约定开竣工时间', ''),
                    'progress': excel_row.get('工程建设情况', ''),
                    'service_date': excel_row.get('服务日期', ''),
                    'service_record': excel_row.get('服务记录', ''),
                    'color': get_progress_color(excel_row.get('工程建设情况', '')),
                    '_no_geom': True,
                },
            })

    return {
        'type': 'FeatureCollection',
        'features': features,
        'metadata': {
            'total': len(features),
            'with_geometry': sum(1 for f in features if not f['properties'].get('_no_geom')),
            'without_geometry': sum(1 for f in features if f['properties'].get('_no_geom')),
        },
    }


def save_uploaded_file(file, filename):
    """Save uploaded file to uploads directory. Returns saved path."""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    filepath = os.path.join(UPLOAD_DIR, filename)
    file.save(filepath)
    return filepath


def replace_gdb(zip_path):
    """Replace GDB directory from uploaded zip. Extracts to temp then replaces."""
    import zipfile
    extract_dir = os.path.join(UPLOAD_DIR, '_gdb_extract')
    if os.path.exists(extract_dir):
        shutil.rmtree(extract_dir)
    os.makedirs(extract_dir)
    with zipfile.ZipFile(zip_path, 'r') as z:
        z.extractall(extract_dir)
    gdb_dirs = []
    for root, dirs, files in os.walk(extract_dir):
        for d in dirs:
            if d.endswith('.gdb'):
                gdb_dirs.append(os.path.join(root, d))
    if gdb_dirs:
        src_gdb = gdb_dirs[0]
        if os.path.exists(GDB_PATH):
            shutil.rmtree(GDB_PATH)
        shutil.copytree(src_gdb, GDB_PATH)
        return True
    return False
