"""
Main filemanager package - contains blueprint
"""

import os
import io
import json
import datetime
from collections import OrderedDict

from flask import (
    Blueprint,
    request,
    make_response,
    send_from_directory,
    abort,
    url_for,
    render_template,
)
from flask_login import login_required

from framework.logger import get_logger

__author__ = 'Stephen Brown (Little Fish Solutions LTD)'

package_name = __name__.split('.')[0]
log = get_logger(package_name)

_initialised = False
_access_control_function = None
_custom_config_json_path = None
_custom_init_js_path = None
_FILE_PATH = None
_URL_PREFIX = None

IMAGE_EXTENSIONS = {'gif', 'jpg', 'jpeg', 'png'}

filemanager_blueprint = Blueprint(
    'flaskfilemanager',
    __name__,
    url_prefix='/flaskfilemanager',
    template_folder='templates',
    static_folder='RichFilemanager',
    static_url_path='',
)


def set_access_control_function(fun):
    global _access_control_function
    _access_control_function = fun


def set_custom_config_json_path(filename):
    global _custom_config_json_path
    _custom_config_json_path = filename


def set_custom_init_js_path(filename):
    global _custom_init_js_path
    _custom_init_js_path = filename


def _get_base_root():
    if not _FILE_PATH:
        raise RuntimeError('No FLASKFILEMANAGER_FILE_PATH value configured')
    if os.path.isabs(_FILE_PATH):
        return os.path.realpath(_FILE_PATH)
    return os.path.realpath(os.path.join(os.getcwd(), _FILE_PATH))


def _resolve_safe_paths(web_path):
    """
    웹 경로를 정규화하고 루트 디렉터리 내부에 있는지 검증합니다.
    반환값: (normalized_web_rel_path, abs_os_path) 또는 루트 이탈 시 (None, None)
    """
    if web_path is None:
        return None, None

    raw = str(web_path).strip()
    if not raw or raw == '/':
        root = _get_base_root()
        return '/', root

    # 백슬래시 통일 후 상대 경로 정규화
    cleaned = raw.replace('\\', '/').lstrip('/')
    norm_rel = os.path.normpath(cleaned)

    if norm_rel in ('.', ''):
        root = _get_base_root()
        return '/', root

    if norm_rel == '..' or norm_rel.startswith('../'):
        return None, None

    root = _get_base_root()
    abs_target = os.path.realpath(os.path.join(root, norm_rel))

    # 루트 디렉터리 경계 확인
    if abs_target != root and not abs_target.startswith(root + os.sep):
        return None, None

    web_rel = '/' + norm_rel.replace(os.sep, '/')
    return web_rel, abs_target


def _check_access_or_abort():
    if _access_control_function and not _access_control_function():
        abort(404)


def init(
    app,
    register_blueprint=True,
    url_prefix='/fm',
    access_control_function=None,
    custom_config_json_path=None,
    custom_init_js_path=None,
):
    global _initialised, _FILE_PATH, _URL_PREFIX

    if _initialised:
        raise Exception('Flask Filemanager can only be registered once!')

    _initialised = True
    _URL_PREFIX = url_prefix

    _FILE_PATH = app.config.get('FLASKFILEMANAGER_FILE_PATH')
    if not _FILE_PATH:
        raise Exception('No FLASKFILEMANAGER_FILE_PATH value in config')

    log.info('File Manager Using file path: {}'.format(_FILE_PATH))

    if access_control_function:
        set_access_control_function(access_control_function)

    if custom_config_json_path:
        set_custom_config_json_path(custom_config_json_path)
        log.info('File Manager using custom config.json path: {}'.format(custom_config_json_path))

    if custom_init_js_path:
        set_custom_init_js_path(custom_init_js_path)
        log.info('File Manager using custom init.js path: {}'.format(custom_init_js_path))

    if register_blueprint:
        log.info('Registering filemanager blueprint to {}'.format(url_prefix))
        app.register_blueprint(filemanager_blueprint)


def get_root_path():
    return _FILE_PATH


def json_to_response(json_data, mime_type='application/json'):
    response = make_response(json_data)
    response.headers['Content-Type'] = mime_type
    return response


def dict_to_response(dict_data, mime_type='application/json'):
    return json_to_response(json.dumps(dict_data, ensure_ascii=False), mime_type)


def error(message, short_name=None, code='-1'):
    log.error('Filemanager ERROR {} : {}'.format(code, message))
    return {
        'errors': [
            {
                'id': short_name if short_name else 'Error {}'.format(code),
                'title': message,
                'code': code,
            }
        ]
    }


def web_path_to_local(path):
    return path.lstrip('/')


def web_path_to_os_path(path):
    _, abs_path = _resolve_safe_paths(path)
    if abs_path is not None:
        return abs_path
    return os.path.join(_get_base_root(), path.lstrip('/'))


def get_url_path(path):
    return url_for('flaskfilemanager.userfile', filename='') + path.lstrip('/')


@filemanager_blueprint.route('/')
@filemanager_blueprint.route('/index.html')
@login_required
def index():
    _check_access_or_abort()
    return render_template('flaskfilemanager_index.html')


@filemanager_blueprint.route('/config/filemanager.config.json')
@login_required
def filemanager_config_json():
    if _custom_config_json_path:
        parts = os.path.split(_custom_config_json_path)
        return send_from_directory(parts[0], parts[1])
    return filemanager_blueprint.send_static_file('config/filemanager.config.json')


@filemanager_blueprint.route('/config/filemanager.init.js')
@login_required
def filemanager_init_js():
    if _custom_init_js_path:
        parts = os.path.split(_custom_init_js_path)
        return send_from_directory(parts[0], parts[1])
    return filemanager_blueprint.send_static_file('config/filemanager.init.js')


@filemanager_blueprint.route('/userfiles/<path:filename>')
@login_required
def userfile(filename):
    norm_rel, abs_path = _resolve_safe_paths(filename)
    if not norm_rel or not abs_path:
        abort(400)
    if not os.path.exists(abs_path):
        abort(404)
    return send_from_directory(_get_base_root(), web_path_to_local(norm_rel))


@filemanager_blueprint.route('/connectors/py/filemanager.py')
@login_required
def connector():
    _check_access_or_abort()
    log.debug(request.args)

    mode = request.args.get('mode')
    resp = None

    if mode == 'initiate':
        resp = initiate()
    elif mode == 'getfolder':
        resp = get_folder()
    elif mode == 'getfile':
        resp = get_file()
    elif mode == 'addfolder':
        resp = add_folder()
    elif mode == 'rename':
        resp = rename_file()
    elif mode == 'move':
        resp = move_file()
    elif mode == 'copy':
        resp = copy_file()
    elif mode == 'editfile':
        resp = edit_file()
    elif mode == 'delete':
        resp = delete_file()
    elif mode == 'download':
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            resp = get_file()
        else:
            return download_file()
    elif mode == 'getimage':
        return get_image()
    elif mode == 'readfile':
        resp = error('Non implemented: readfile')
    elif mode == 'summarize':
        resp = error('Non implemented: summarize')

    if resp is not None:
        if 'errors' in resp:
            return dict_to_response(resp)
        return dict_to_response({'data': resp})

    return dict_to_response(error('Unknown GET mode: %s' % mode))


@filemanager_blueprint.route('/connectors/py/filemanager.py', methods=['POST'])
@login_required
def post_connector():
    _check_access_or_abort()
    log.debug('POST: %s' % request.form)
    log.debug('files: %s' % request.files)

    mode = request.form.get('mode')
    resp = None

    if mode == 'upload':
        resp = upload_file()
    elif mode == 'savefile':
        resp = save_file()
    elif mode == 'extract':
        resp = error('Non implemented: extract')

    if resp is not None:
        if 'errors' in resp:
            return dict_to_response(resp)
        return dict_to_response({'data': resp})

    return dict_to_response(error('Unknown POST mode: %s' % mode))


def initiate():
    return {
        'id': '/',
        'type': 'initiate',
        'attributes': {
            'config': {
                'options': {
                    'culture': 'en',
                },
                'security': {
                    'allowFolderDownload': True,
                    'readOnly': False,
                    'extensions': {
                        'ignoreCase': False,
                        'policy': 'DISALLOW_LIST',
                        'restrictions': [],
                    },
                },
            }
        },
    }


def get_file(path=None, content=None):
    if path is None:
        path = request.args.get('path')

    if not path:
        return error('No path in request')

    norm_path, os_file_path = _resolve_safe_paths(path)
    if not norm_path or not os_file_path:
        return error('Invalid path: %s' % path)

    if not os.path.exists(os_file_path):
        return error('File does not exist: %s' % norm_path)

    is_dir = os.path.isdir(os_file_path)
    if is_dir:
        file_type = 'folder'
        if not norm_path.endswith('/'):
            norm_path += '/'
        filename = os.path.basename(norm_path.rstrip('/'))
        extension = ''
    else:
        file_type = 'file'
        filename = os.path.basename(norm_path)
        extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''

    try:
        stat_info = os.stat(os_file_path)
    except OSError as e:
        return error('Failed to read file metadata: %s' % e)

    ctime = int(stat_info.st_ctime)
    mtime = int(stat_info.st_mtime)

    width = 0
    height = 0
    if not is_dir and extension in IMAGE_EXTENSIONS:
        try:
            from PIL import Image
            with Image.open(os_file_path) as im:
                width, height = im.size
        except Exception:
            log.exception('Error loading image "{}" to get width and height'.format(os_file_path))

    attributes = {
        'name': filename,
        'path': get_url_path(norm_path),
        'readable': 1 if os.access(os_file_path, os.R_OK) else 0,
        'writeable': 1 if os.access(os_file_path, os.W_OK) else 0,
        'created': datetime.datetime.fromtimestamp(ctime).strftime('%Y-%m-%d %H:%M:%S'),
        'modified': datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S'),
        'timestamp': mtime,
        'width': width,
        'height': height,
        'size': stat_info.st_size,
    }

    if content is not None:
        attributes['content'] = content

    return {
        'id': norm_path,
        'type': file_type,
        'attributes': attributes,
    }


def edit_file():
    path = request.args.get('path')
    if not path:
        return error('No path in request')

    norm_path, os_file_path = _resolve_safe_paths(path)
    if not norm_path or not os_file_path:
        return error('Invalid path: %s' % path)

    if not os.path.exists(os_file_path) or os.path.isdir(os_file_path):
        return error('File not found: %s' % norm_path)

    try:
        from tool_base import ToolBaseFile
        content = ToolBaseFile.read(os_file_path)
    except Exception as e:
        return error('Failed to read file: %s' % e)

    return get_file(path=norm_path, content=content)


def get_folder():
    web_path = request.args.get('path')
    if not web_path:
        return error('No path in request')

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if not os.path.exists(os_path):
        return error('Path does not exist: %s' % norm_path)

    if not os.path.isdir(os_path):
        return error('Path is not a directory: %s' % norm_path)

    try:
        file_list = os.listdir(os_path)
    except OSError as e:
        return error('Failed to list directory: %s' % e)

    file_list.sort(key=lambda s: s.lower())
    out = OrderedDict()

    base_web = '' if norm_path == '/' else norm_path.rstrip('/')

    for f in file_list:
        item_os_path = os.path.join(os_path, f)
        if os.path.isdir(item_os_path):
            wpath = '{}/{}'.format(base_web, f)
            item_info = get_file(wpath)
            if 'errors' not in item_info:
                out[wpath] = item_info

    for f in file_list:
        item_os_path = os.path.join(os_path, f)
        if not os.path.isdir(item_os_path):
            wpath = '{}/{}'.format(base_web, f)
            item_info = get_file(wpath)
            if 'errors' not in item_info:
                out[wpath] = item_info

    return out


def rename_file():
    web_old_path = request.args.get('old')
    if not web_old_path:
        return error('No old path specified')

    new_name = request.args.get('new')
    if not new_name:
        return error('No new name specified')

    if '/' in new_name or '\\' in new_name or new_name in ('.', '..'):
        return error('Invalid new name: %s' % new_name)

    norm_old, os_old_path = _resolve_safe_paths(web_old_path)
    if not norm_old or not os_old_path:
        return error('Invalid old path: %s' % web_old_path)

    if not os.path.exists(os_old_path):
        return error('Source does not exist: %s' % norm_old)

    old_name = os.path.basename(os_old_path)
    if old_name == new_name:
        return error('Old name and new name are the same!')

    os_new_path = os.path.join(os.path.dirname(os_old_path), new_name)
    parent_web = os.path.dirname(norm_old.rstrip('/'))
    web_new_path = ('/' + new_name) if parent_web in ('', '/') else '{}/{}'.format(parent_web, new_name)

    norm_new, resolved_new_os = _resolve_safe_paths(web_new_path)
    if not norm_new or not resolved_new_os:
        return error('Invalid target path')

    if os.path.exists(resolved_new_os):
        return error('A file with that name (%s) already exists' % new_name)

    try:
        os.rename(os_old_path, resolved_new_os)
    except Exception as e:
        return error('Operation failed: %s' % e)

    return get_file(norm_new)


def move_file():
    web_old_path = request.args.get('old')
    if not web_old_path:
        return error('No old path specified')

    web_new_path = request.args.get('new')
    if not web_new_path:
        return error('No new path specified')

    norm_old, os_old_path = _resolve_safe_paths(web_old_path)
    norm_new_dir, os_new_dir = _resolve_safe_paths(web_new_path)
    if not norm_old or not os_old_path or not norm_new_dir or not os_new_dir:
        return error('Invalid source or destination path')

    if not os.path.exists(os_old_path):
        return error('Source does not exist: %s' % norm_old)

    if not os.path.exists(os_new_dir) or not os.path.isdir(os_new_dir):
        return error('Destination directory does not exist: %s' % norm_new_dir)

    old_name = os.path.basename(os_old_path.rstrip('/'))
    os_dest_path = os.path.join(os_new_dir, old_name)
    base_web = '' if norm_new_dir == '/' else norm_new_dir.rstrip('/')
    web_dest_path = '{}/{}'.format(base_web, old_name)

    if os.path.exists(os_dest_path):
        return error('A file with that name (%s) already exists' % old_name)

    try:
        os.rename(os_old_path, os_dest_path)
    except Exception as e:
        return error('Operation failed: %s' % e)

    return get_file(web_dest_path)


def copy_file():
    web_old_path = request.args.get('source')
    if not web_old_path:
        return error('No old path specified')

    web_new_path = request.args.get('target')
    if not web_new_path:
        return error('No new path specified')

    norm_old, os_old_path = _resolve_safe_paths(web_old_path)
    norm_new_dir, os_new_dir = _resolve_safe_paths(web_new_path)
    if not norm_old or not os_old_path or not norm_new_dir or not os_new_dir:
        return error('Invalid source or target path')

    if not os.path.exists(os_old_path):
        return error('Source does not exist: %s' % norm_old)

    if not os.path.exists(os_new_dir) or not os.path.isdir(os_new_dir):
        return error('Target directory does not exist: %s' % norm_new_dir)

    old_name = os.path.basename(os_old_path.rstrip('/'))
    os_dest_path = os.path.join(os_new_dir, old_name)
    target_name = old_name

    if os.path.exists(os_dest_path):
        stem, ext = os.path.splitext(old_name)
        target_name = '{} copy{}'.format(stem, ext)
        os_dest_path = os.path.join(os_new_dir, target_name)

    base_web = '' if norm_new_dir == '/' else norm_new_dir.rstrip('/')
    web_dest_path = '{}/{}'.format(base_web, target_name)

    try:
        import framework.common.celery as celery_task
        if os.path.isdir(os_old_path):
            celery_task.copytree(os_old_path, os_dest_path)
        else:
            celery_task.copy(os_old_path, os_dest_path)
    except Exception as e:
        return error('Operation failed: %s' % e)

    return get_file(web_dest_path)


def add_folder():
    web_path = request.args.get('path')
    if not web_path:
        return error('No path specified')

    name = request.args.get('name')
    if not name:
        return error('No name for new folder')

    if '/' in name or '\\' in name or name in ('.', '..'):
        return error('Invalid folder name: %s' % name)

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if not os.path.exists(os_path):
        return error("Path %s doesn't exist" % norm_path)

    if not os.path.isdir(os_path):
        return error('Path %s is not a directory' % norm_path)

    os_new_path = os.path.join(os_path, name)
    if os.path.exists(os_new_path):
        return error('File already exists')

    try:
        os.mkdir(os_new_path)
    except Exception as e:
        return error('Operation failed: %s' % e)

    base_web = '' if norm_path == '/' else norm_path.rstrip('/')
    return get_file('{}/{}'.format(base_web, name))


def upload_file():
    web_path = request.form.get('path')
    if not web_path:
        return error('No path in query')

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if not os.path.exists(os_path):
        return error("Path %s doesn't exist" % norm_path)

    if not os.path.isdir(os_path):
        return error('Path %s is not a directory' % norm_path)

    uploaded_file = request.files.get('files')
    if not uploaded_file or not uploaded_file.filename:
        return error('No uploaded file provided')

    filename = os.path.basename(uploaded_file.filename)
    if not filename or filename in ('.', '..'):
        return error('Invalid uploaded filename')

    os_dest_path = os.path.join(os_path, filename)
    if os.path.exists(os_dest_path):
        return error('Upload failed: file %s already exists' % os_dest_path)

    try:
        data = uploaded_file.read()
        log.info('Uploading file to {}'.format(os_dest_path))
        with open(os_dest_path, 'wb') as f:
            f.write(data)
    except Exception as e:
        return error('Upload failed: %s' % e)

    base_web = '' if norm_path == '/' else norm_path.rstrip('/')
    return [get_file('{}/{}'.format(base_web, filename))]


def save_file():
    web_path = request.form.get('path')
    if not web_path:
        return error('No path in query')

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if not os.path.exists(os_path):
        return error("Path %s doesn't exist" % norm_path)

    if os.path.isdir(os_path):
        return error('Path %s is a directory' % norm_path)

    content = request.form.get('content')
    if content is None:
        return error('No content')

    try:
        log.info('Overwriting file {}'.format(os_path))
        with open(os_path, 'w', encoding='utf-8') as f:
            f.write(content)
    except Exception as e:
        return error('Failed to save file: %s' % e)

    return get_file(norm_path)


def replace_file():
    web_path = request.form.get('newfilepath')
    if not web_path:
        return error('No path in query')

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if not os.path.exists(os_path):
        return error("Path %s doesn't exist" % norm_path)

    if os.path.isdir(os_path):
        return error('Path %s is not a valid file' % norm_path)

    if not request.files:
        return error('No replacement file provided')

    uploaded_file = next(iter(request.files.values()))

    try:
        data = uploaded_file.read()
        with open(os_path, 'wb') as f:
            f.write(data)
    except Exception as e:
        return error('Failed to replace file: %s' % e)

    path_parts = os.path.split(norm_path)
    parent_part = path_parts[0] if path_parts[0] else '/'

    return {
        'Path': parent_part,
        'Name': path_parts[-1],
        'Error': '',
        'Code': 0,
    }


def delete_file():
    web_path = request.args.get('path')
    if not web_path:
        return error('No path in query')

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        return error('Invalid path: %s' % web_path)

    if norm_path == '/':
        return error("Can't delete root")

    if not os.path.exists(os_path):
        return error("File %s doesn't exist" % norm_path)

    response = get_file(norm_path)
    if 'errors' in response:
        return response

    if os.path.isdir(os_path):
        try:
            log.info('Deleting directory: {}'.format(os_path))
            import framework.common.celery as celery_task
            celery_task.rmtree(os_path)
        except Exception as e:
            return error('Operation failed: %s' % e)
    else:
        try:
            log.info('Deleting file: {}'.format(os_path))
            os.remove(os_path)
        except Exception as e:
            return error('Operation failed: %s' % e)

    return response


def download_file():
    web_path = request.args.get('path')
    if not web_path:
        abort(400)

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        abort(400)

    if not os.path.exists(os_path):
        abort(404)

    root = _get_base_root()
    download_rel = web_path_to_local(norm_path)

    if os.path.isdir(os_path):
        try:
            from tool_base import ToolBaseFile
            zip_os_path = ToolBaseFile.makezip(os_path, zip_folder='tmp')
            resolved_zip = os.path.realpath(zip_os_path)
            if resolved_zip == root or not resolved_zip.startswith(root + os.sep):
                abort(400)
            download_rel = os.path.relpath(resolved_zip, root).replace(os.sep, '/')
        except Exception:
            log.exception('Failed to create zip archive for directory: {}'.format(os_path))
            abort(500)

    return send_from_directory(root, download_rel, as_attachment=True)


def get_image():
    web_path = request.args.get('path')
    if not web_path:
        return dict_to_response(error('No path in request'))

    norm_path, os_path = _resolve_safe_paths(web_path)
    if not norm_path or not os_path:
        abort(400)

    if not os.path.exists(os_path):
        abort(404)

    if os.path.isdir(os_path):
        return dict_to_response(error('Requested image is actually a directory!'))

    root = _get_base_root()
    return send_from_directory(root, web_path_to_local(norm_path), as_attachment=True)
