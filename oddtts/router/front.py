
from flask import Blueprint, render_template, request, session, redirect, send_from_directory, send_file
from werkzeug.utils import secure_filename

import oddtts.oddtts_config as config

bp = Blueprint('front', __name__, url_prefix='')

@bp.route('/favicon.ico')
def favicon():
    return send_file('static/favicon.ico')
@bp.route('/')
def index():
    return render_template('index.html', servercfg=config, username=session.get("user", ""))

@bp.route('/settings')
def settings():
    return render_template('settings.html', servercfg=config, username=session.get("user", ""), version=config.APP_VERSION)
