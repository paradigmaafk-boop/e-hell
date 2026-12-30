import os
import base64
import gzip
import hashlib
import json
import mimetypes
import re
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps
from io import BytesIO
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, Response)
import pandas as pd
from database import (
    init_db, check_user, save_rating, get_latest_rating, get_total_rating,
    get_player_history, get_all_players, get_average_history,
    get_nicknames_with_history, get_total_player_history, get_total_average_history,
    get_all_rating_types,
    get_site_stats,
    get_rating_display_name, add_nickname_alias, get_nickname_aliases,
    get_alias_resolutions,
    delete_nickname_alias, reset_rating, delete_player, delete_player_from_all_ratings,
    add_vacation_record, get_all_vacation_records, delete_vacation_record,
    create_slide, get_all_slides, get_slide_by_id, update_slide, update_slide_position, delete_slide,
    increment_slide_views, set_apply_slide,
    reorder_slides,
    create_application, get_applications, count_unread_applications,
    mark_all_applications_read, delete_application,
    create_media_asset, get_media_assets, get_media_asset,
    get_media_asset_preview, get_media_assets_without_previews, set_media_preview,
    update_media_asset_title,
    delete_media_asset, count_media_asset_usage, migrate_static_media_urls,
    clear_slide_media,
    get_connection,
    get_user_by_id, get_all_users, get_all_users_with_squads,
    register_user, update_user_username, update_user_password,
    touch_user_last_login,
    update_user_role, link_user_nickname, unlink_user_nickname,
    delete_user, get_linked_nicknames,
    give_apple, get_apples_given_this_week, get_apples_received_map,
    get_apples_received_for, get_apple_givers_for, get_apples_ranking, reset_apples,
    reset_apples_given_by_user,
    give_gold_bolt, get_gold_bolts_received_map, get_gold_bolts_bonus_map,
    get_gold_bolts_summary, get_gold_bolt_givers_for, get_all_gold_bolts,
    get_events_rating, get_events_player_history, get_bolt_bonus_history,
    get_duel_union_average, get_gold_bolt_value, recalculate_gold_bolt_bonuses,
    reset_gold_bolts, reset_gold_bolts_given_by_user, reset_gold_bolts_for_player,
    add_player_to_rating, update_player_points,
    get_setting, set_setting,
    update_user_squads, get_squads_by_nickname_map,
    get_last_update_date,
    associate_players, get_all_merge_records,
    get_all_duel_players_with_points,
    get_all_arcadia_players_with_points,
    # Карта штата:
    get_state_legend, add_state_legend, delete_state_legend,
    get_state_cells, save_state_cells,
    create_state_map, update_state_map, update_state_map_legend, get_state_map,
    get_state_maps_for_user, get_all_state_maps, get_state_map_access,
    get_state_access_users, set_state_map_access, can_edit_state_map,
    get_state_map_access_details,
    can_view_state_map, get_state_access_lists, create_state_access_list,
    delete_state_access_list, get_linked_players,
    reservoir_game_date, clear_old_reservoir_signups, get_reservoir_signups,
    has_reservoir_signup, add_reservoir_signup, remove_reservoir_signup,
    get_reservoir_map_data, save_reservoir_map_data,
    get_reservoir_auto_state, save_reservoir_auto_state,
    create_alliance, get_alliance_by_abbr, get_alliance_by_id, list_alliances,
    set_alliance_admin, get_alliance_map_data, save_alliance_map_data,
    get_alliance_auto_state, save_alliance_auto_state,
    get_alliance_signups, has_alliance_signup, add_alliance_signup,
    remove_alliance_signup, clear_old_alliance_signups,
    delete_state_map, delete_all_state_maps,
)
from werkzeug.utils import secure_filename

mimetypes.add_type('font/woff2', '.woff2')
mimetypes.add_type('font/woff', '.woff')

app = Flask(__name__)
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 3600
app.secret_key = os.environ.get('SECRET_KEY', 'your_secret_key_here_change_it_to_something_secret')

SUPPORTED_LANGUAGES = ('ru', 'en')


def current_language():
    lang = request.cookies.get('lang', 'ru')
    return lang if lang in SUPPORTED_LANGUAGES else 'ru'


@app.route('/language/<lang>')
def set_language(lang):
    if lang not in SUPPORTED_LANGUAGES:
        lang = 'ru'
    next_url = request.args.get('next') or request.referrer or '/'
    if not next_url.startswith('/') or next_url.startswith('//'):
        next_url = '/'
    response = redirect(next_url)
    response.set_cookie('lang', lang, max_age=60 * 60 * 24 * 365, samesite='Lax')
    return response


@app.before_request
def sync_last_login():
    """Отмечаем последнюю авторизацию для уже открытой сессии.

    Нужно, чтобы дата появилась у пользователей, которые вошли до
    появления поля last_login, без повторного входа.
    """
    if request.path.startswith('/static/'):
        return None
    user_id = session.get('user_id')
    if not user_id or session.get('last_login_synced'):
        return None
    touch_user_last_login(user_id)
    session['last_login_synced'] = True
    return None


@app.after_request
def compress_response(response):
    """Сжимаем крупные текстовые ответы: страницы весят заметно меньше."""
    if request.path.startswith('/static/') and response.status_code == 200:
        # Файлы с ?v= неизменны: их можно кэшировать на год. Без версии —
        # неделя, чтобы не отдавать старую картинку после обновления.
        if request.args.get('v'):
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        else:
            response.headers['Cache-Control'] = 'public, max-age=604800'
        response.headers.pop('Expires', None)
    if response.mimetype == 'text/html' and response.status_code == 200:
        # no-store отключал bfcache и кросс-документные View Transitions.
        # private + no-cache оставляет страницу персональной, но разрешает
        # браузеру хранить её и переиспользовать при переходах.
        response.headers['Cache-Control'] = 'private, no-cache'
        response.headers.pop('Pragma', None)
        response.headers.pop('Expires', None)
    if request.method == 'HEAD':
        return response
    # Flask отдаёт статику через WSGI-обёртку (direct_passthrough). Раньше
    # из-за этого CSS и JS уходили без gzip: style.css весил 68 КБ вместо ~13.
    if response.direct_passthrough:
        response.direct_passthrough = False
    if response.status_code < 200 or response.status_code >= 300:
        return response
    if response.headers.get('Content-Encoding'):
        return response
    if 'gzip' not in request.headers.get('Accept-Encoding', '').lower():
        return response
    mimetype = (response.mimetype or '').lower()
    if not (mimetype.startswith('text/') or mimetype in (
            'application/json', 'application/javascript', 'image/svg+xml',
            'application/xml', 'text/xml')):
        return response
    data = response.get_data()
    if len(data) < 1024:
        return response
    response.set_data(gzip.compress(data, 6))
    response.headers['Content-Encoding'] = 'gzip'
    response.headers['Content-Length'] = str(len(response.get_data()))
    response.headers.add('Vary', 'Accept-Encoding')
    return response


SKIP_LINK = '<a class="skip-link" href="#content">Перейти к содержимому</a>'
THEME_INIT = (
    '<script data-theme-init>'
    'try{if(localStorage.getItem("theme")==="light"){document.body.classList.add("light-theme");}}catch(e){}'
    '</script>'
)


def _page_h1(html):
    """Берёт осмысленный заголовок из <title>, чтобы страницы без h1 не теряли структуру."""
    match = re.search(r'<title>(.*?)</title>', html, re.S | re.I)
    if not match:
        return ''
    title = re.sub(r'<[^>]+>', '', match.group(1))
    title = title.split('|')[0].strip()
    title = re.sub(r'\s+', ' ', title)
    return title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _inject_landmarks(html):
    """Добавляет skip-link, инициализацию темы, <main> и h1 без правки 29 шаблонов."""
    if '<body' not in html:
        return html
    body_open = re.search(r'<body\b[^>]*>', html)
    if body_open:
        prefix = ''
        if 'class="skip-link"' not in html:
            prefix += SKIP_LINK
        if 'data-theme-init' not in html:
            prefix += THEME_INIT
        if prefix:
            html = html[:body_open.end()] + prefix + html[body_open.end():]

    if '<main' in html:
        # В части шаблонов <main> уже есть, но без id/tabindex — skip-link
        # должен куда-то вести и уметь поставить фокус.
        existing = re.search(r'<main\b([^>]*)>', html)
        if existing:
            attrs = existing.group(1)
            changed = False
            if 'id="content"' not in attrs:
                if 'id=' in attrs:
                    attrs = re.sub(r'id="[^"]*"', 'id="content"', attrs, count=1)
                else:
                    attrs = ' id="content"' + attrs
                changed = True
            if 'tabindex=' not in attrs:
                attrs += ' tabindex="-1"'
                changed = True
            if changed:
                html = html[:existing.start()] + '<main' + attrs + '>' + html[existing.end():]
    else:
        nav_close = re.search(r'</nav>', html)
        if nav_close:
            pos = nav_close.end()
        else:
            body_open = re.search(r'<body\b[^>]*>', html)
            pos = body_open.end() if body_open else None
        if pos is not None:
            html = html[:pos] + '\n<main id="content" class="content-main" tabindex="-1">' + html[pos:]
            if '</body>' in html:
                html = html.replace('</body>', '</main>\n</body>', 1)
            else:
                html += '</main>'

    if '<h1' not in html:
        title = _page_h1(html)
        main_open = re.search(r'<main\b[^>]*>', html)
        if title and main_open:
            html = html[:main_open.end()] + f'\n<h1 class="sr-only">{title}</h1>' + html[main_open.end():]
    return html


@app.after_request
def inject_language_switcher(response):
    if response.mimetype != 'text/html':
        return response
    try:
        html = response.get_data(as_text=True)
    except Exception:
        return response
    if request.path.startswith('/admin'):
        response.set_data(_inject_landmarks(html))
        return response
    lang = current_language()
    html = re.sub(r'(<html\b[^>]*?)\s+lang="[^"]*"', r'\1', html, count=1)
    html = re.sub(r'<html\b', f'<html lang="{lang}"', html, count=1)
    next_path = request.full_path.rstrip('?') or '/'
    is_admin_user = session.get('role') in ('admin', 'super_admin')
    unread_apps = count_unread_applications() if is_admin_user else 0
    payload = json.dumps({
        'lang': lang,
        'next': next_path,
        'admin': is_admin_user,
        'unread': unread_apps,
    }, ensure_ascii=False)
    script = (
        f'<script>window.__I18N__ = {payload};</script>'
        '<script src="/static/i18n.js?v=6" defer></script>'
        + ('<script src="/static/i18n_en.js?v=1" defer></script>' if lang == 'en' else '')
        + '<script src="/static/holiday.js?v=4" defer></script>'
        + '<script src="/static/nav_extra.js?v=3" defer></script>'
    )
    if '</body>' in html:
        html = html.replace('</body>', script + '</body>', 1)
    else:
        html += script
    response.set_data(_inject_landmarks(html))
    response.headers['Vary'] = 'Cookie'
    return response


UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'xlsx', 'xls'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024

# Медиа для карусели храним в БД: файловая система контейнера
# очищается при каждом передеплое.
ALLOWED_MEDIA_EXTENSIONS = {
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'webp': 'image/webp',
    'gif': 'image/gif',
    'avif': 'image/avif',
    'mp4': 'video/mp4',
    'webm': 'video/webm',
    'ogg': 'video/ogg',
}

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

CAROUSEL_FOLDER = os.path.join('static', 'carousel')
if not os.path.exists(CAROUSEL_FOLDER):
    os.makedirs(CAROUSEL_FOLDER)

APPLES_PER_WEEK = 5
MEMO_SLIDES = [
    (
        "КАК ИГРАТЬ ЭТОТ HELL 1",
        "В штате нет правил, делай что хочешь, но помни, что кроме тебя здесь есть и другие люди, кроме нас есть и другие союзы. Сожжешь кого-то и может прилететь мстя, как персонально тебе, так и всем нам. Обидел кого-то в чате и тебе в ответ могут что-то нехорошее сказать. Это не значит что нельзя жечь, просто всегда заранее думай о том, каковы будут последствия и готовы ли ты и твои друзья с ними столкнуться."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 2",
        "В союзе правила есть, но это не запреты, ограничения или что-то подобное, как в других штатах, а система ротации, вокруг которой крутится вся организация процессов. Мы играем по ней с первого сезона и она с каждым разом все лучше и лучше. Коротко: 5% игроков, которые меньше всего вкладывались в игру союза, переходят в наш второй союз WOK. Это не академия и не афк ферма, там играют живые люди, у нас с ними заключено соглашение."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 3",
        "Соглашение с WOK предполагает, что мы ежесезонно по ротации туда направляем игроков, а WOK нам по нашему запросу помогает кадровыми ресурсами, например: у нас в союзе 10 пустых мест, впереди тяжелая аркадия, чтобы не идти пустыми мы пишем в WOK, они приходят на арку и помогают."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 4",
        "Вернемся к системе ротации, как это работает. В течение сезона тебе не надо ничего особого делать, просто играй в любимую игру, наслаждайся общением, жизнь одна, кайфуй. Р4 самостоятельно снимают статистику: дуэль, аркадия, посещение ивентов. Если ты что-то делаешь, то ты молодец, а если ты бездельничаешь и никак не продвигаешь свою команду к победе, то, вероятно, ты перейдешь во второй союз."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 5",
        "Рейтинг дуэли - это не значит, что ты ДОЛЖЕН каждый раз выполнять НОРМУ. Ты можешь на этой дуэли собрать 100500 млн, а на следующей поехать к бабушке и не заходить в игру вообще. Ничего страшного, мы собираем данные целый сезон и в течение сезона результаты суммируются накопительным эффектом. Значения дуэли делим на 1000 чтобы цифры были более читаемые."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 6",
        "Рейтинг аркадии - ЕСЛИ МЫ ПОБЕДИЛИ, то губер видит нанесенный по аркадии урон, этот урон делится на 10000 и плюсуется к рейтингу дуэли. Для понимания - топ 1 за прошлый сезон набрал на дуэлях 3 млн, а на арке 600 тыс. То есть, нельзя сказать, что основное, это аркадия, но и нельзя сказать, что все решает только дуэль."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 7",
        "Рейтинг посещаемости, он же рейтинг болтов - игроки приходят на ивенты типа меди, нефти, драконьего острова, осады зараженных и за это получают золотой болт. Каждый «золотой болт» дает 50% от среднего значения набранного всеми игроками за последнюю дуэль."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 8",
        "Система может показаться бесчеловечной, суровой, несправедливой и т.д., но, повторюсь, мы постоянно ее совершенствуем. Например, система предусматривает наличие «иммунитета» от ротации, чтобы защитить друга от ротации, если он слабовато играет, нужно лишь дарить ему яблоки. Яблоки обновляются раз в неделю и копятся. Топ 5 по яблокам защищены от ротации."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 9",
        "Все это, а еще калькуляторы по прокачке, по черепашке, есть на нашем сайте e-hell.ru. Раз ты тут, значит зарегался. После регистрации нужно привязать свою учетку к конкретному никнейму в рейтинге, который появится на выходных после твоего прилета в наш штат. Важно, что рейтинг появится только чтобы новые игроки смогли привязаться к нику, после этого мы обнулим все очки и начнем рейтинг с чистого листа чтобы все участники были в равных условиях."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 10",
        "Мы губеры штата, титулы губера раздаем по запросу, для этого пиши р5 в ЛС, если титул никем не занят, ты его получишь. Титулы можно просить заранее. Баффы включаются так: понедельник тренировка и скорость сбора, вторник стройка, среда исследования, суббота лечение. Баффы включаются накануне вечером."
    ),
    (
        "КАК ИГРАТЬ ЭТОТ HELL 11",
        "Офицеры: управление союзом делегировано офицерам, каждый выполняет функции в своем «домене», домены разделены так: Варлорд - ивенты, дуэли, аркадии. Дипломат - дипломатия, Стюард - захваты объектов на карте, баффы союза (скорость сбора и тд). Обаятель - рекрутинг, статистика, баффы сезона. Если у тебя остались вопросы, пиши любому офицеру по его направлению или лидеру."
    ),
]
MONTHS_RU = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
             'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']


def format_site_date(value):
    """Дата в формате «27 октября 2026» для карточки статистики."""
    raw = str(value or '')[:10]
    try:
        dt = datetime.strptime(raw, '%Y-%m-%d')
        return f'{dt.day} {MONTHS_RU[dt.month - 1]} {dt.year}'
    except Exception:
        return raw

init_db()

# Все болтики должны стоить одинаково: 50% от среднего по союзу
# за последнее обновление Дуэли. Пересчитываем уже выданные.
try:
    recalculate_gold_bolt_bonuses()
except Exception as _bolt_recalc_error:
    print(f"gold bolt recalculation skipped: {_bolt_recalc_error}")


# ============================================================
# ДЕКОРАТОРЫ
# ============================================================

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы продолжить.')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapper


def linked_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы продолжить.')
            return redirect(url_for('login'))
        user = get_user_by_id(session['user_id'])
        if not user:
            session.clear()
            return redirect(url_for('login'))
        if not user[3]:
            flash('Сначала привяжите себя к нику в рейтинге.')
            return redirect(url_for('register_link'))
        session['linked_nickname'] = user[3]
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    """Полный админ: admin + super_admin. НЕ пропускает state_admin."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы продолжить.')
            return redirect(url_for('login'))
        if session.get('role') not in ('admin', 'super_admin'):
            flash('Доступ только для администратора!')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return wrapper


def super_admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы продолжить.')
            return redirect(url_for('login'))
        if session.get('role') != 'super_admin':
            flash('Доступ только для супер-администратора!')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return wrapper


def state_access_required(f):
    """Раздел «Штат» доступен только авторизованным пользователям
    с привязанным к аккаунту ником."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы открыть раздел «Штат».')
            return redirect(url_for('login'))
        user = get_user_by_id(session['user_id'])
        if not user:
            session.clear()
            return redirect(url_for('login'))
        if not user[3]:
            flash('Раздел «Штат» доступен только участникам с привязанным ником.')
            return redirect(url_for('register_link'))
        session['linked_nickname'] = user[3]
        return f(*args, **kwargs)
    return wrapper


def state_editor_required(f):
    """Доступ к редактированию карты штата: admin, super_admin, state_admin."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Войдите, чтобы продолжить.')
            return redirect(url_for('login'))
        if session.get('role') not in ('admin', 'super_admin', 'state_admin'):
            flash('Доступ только для администратора штата!')
            return redirect(url_for('index'))
        user = get_user_by_id(session['user_id'])
        if not user or not user[3]:
            flash('Редактировать карту штата могут только пользователи с привязанным ником.')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return wrapper


def is_admin():
    return session.get('role') in ('admin', 'super_admin')


def is_super_admin():
    return session.get('role') == 'super_admin'


def is_state_admin():
    return session.get('role') == 'state_admin'


def session_user_linked():
    """Есть ли у текущего пользователя привязанный ник в рейтинге."""
    if not session.get('user_id'):
        return False
    user = get_user_by_id(session['user_id'])
    return bool(user and user[3])


def can_edit_state():
    return session.get('role') in ('admin', 'super_admin', 'state_admin')


def _state_legend_to_json():
    """Возвращает легенду в виде списка словарей {id, color, label}."""
    rows = get_state_legend()
    return [
        {'id': row[0], 'color': row[1], 'label': row[2]}
        for row in rows
    ]


# ============================================================
# УТИЛИТЫ
# ============================================================

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _parse_squad(raw):
    if raw is None:
        return None
    raw = str(raw).strip()
    if raw == '':
        return None

    normalized = raw.replace(',', '.')
    if not re.match(r'^\d*\.?\d*$', normalized):
        return 'err'
    if normalized == '.' or normalized == '':
        return 'err'

    if '.' in normalized:
        int_part, frac_part = normalized.split('.', 1)
        if frac_part == '':
            frac_part = None
        if int_part == '':
            int_part = '0'
    else:
        int_part = normalized
        frac_part = None

    if frac_part is not None:
        frac_part = frac_part[:4]
        if frac_part == '':
            frac_part = None

    if frac_part is None:
        return int_part
    return f"{int_part},{frac_part}"


def build_media_preview(data, mime_type):
    """Лёгкая WebP-версия для быстрой карусели и альбома.

    Оригинал остаётся в БД и доступен по /media/<id>/original.
    """
    if not mime_type.startswith('image/'):
        return None
    try:
        from PIL import Image, ImageOps
    except Exception as e:
        print(f"Pillow is not available, preview skipped: {e}")
        return None
    try:
        img = Image.open(BytesIO(data))
        if getattr(img, 'is_animated', False):
            return None
        img = ImageOps.exif_transpose(img)
        resample = Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.LANCZOS
        img.thumbnail((1920, 1080), resample)
        if img.mode not in ('RGB', 'RGBA'):
            has_alpha = ('A' in img.getbands()) or ('transparency' in img.info)
            img = img.convert('RGBA' if has_alpha else 'RGB')
        out = BytesIO()
        img.save(out, 'WEBP', quality=85, method=6)
        return out.getvalue(), 'image/webp'
    except Exception as e:
        print(f"media preview error: {e}")
        return None


def _media_mime(filename):
    ext = (filename.rsplit('.', 1)[1].lower() if '.' in filename else '')
    return ALLOWED_MEDIA_EXTENSIONS.get(ext)


def _safe_media_name(filename):
    filename = filename or ''
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else 'bin'
    safe = secure_filename(filename)
    # secure_filename может выбросить кириллическое имя целиком.
    if not safe or '.' not in safe or safe.rsplit('.', 1)[1].lower() != ext:
        safe = f"media_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}"
    return safe


def save_media_bytes(filename, data, mime_type, uploaded_by='', title=None):
    preview = build_media_preview(data, mime_type)
    preview_data, preview_mime = preview if preview else (None, None)
    asset_id = create_media_asset(
        filename, mime_type, data, uploaded_by,
        preview_data=preview_data, preview_mime=preview_mime,
        title=title,
    )
    return f"/media/{asset_id}" if asset_id else None


def save_uploaded_media(file, uploaded_by=''):
    """Сохраняет загруженный файл в БД. Возвращает (url, error)."""
    if not file or not file.filename:
        return None, 'Файл не выбран.'
    filename = _safe_media_name(file.filename)
    mime_type = _media_mime(filename)
    if not mime_type:
        return None, 'Разрешены только изображения и видео (png, jpg, webp, gif, mp4, webm, ogg).'
    data = file.read()
    if not data:
        return None, 'Пустой файл.'
    original_title = os.path.splitext(os.path.basename(file.filename))[0].strip()[:120]
    url = save_media_bytes(filename, data, mime_type, uploaded_by,
                           title=original_title or filename)
    if not url:
        return None, 'Не удалось сохранить файл в альбом.'
    return url, None


def save_base64_media(data_url, prefix='poster'):
    if not data_url or ',' not in data_url:
        return None
    try:
        header, encoded = data_url.split(',', 1)
        if 'image' not in header:
            return None
        img_bytes = base64.b64decode(encoded)
        ext = 'jpg'
        mime_type = 'image/jpeg'
        if 'png' in header:
            ext, mime_type = 'png', 'image/png'
        elif 'webp' in header:
            ext, mime_type = 'webp', 'image/webp'
        unique_name = f"{prefix}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{ext}"
        return save_media_bytes(unique_name, img_bytes, mime_type, 'carousel', title='Постер')
    except Exception as e:
        print(f"Error saving base64 media: {e}")
        return None


def import_carousel_seed():
    """Импортирует файлы из static/carousel в БД и переводит слайды на /media/<id>.

    Нужно один раз после перехода на медиа-альбом: так уже загруженные
    фотографии не пропадут при следующем передеплое.
    """
    if not os.path.isdir(CAROUSEL_FOLDER):
        return 0

    try:
        if get_setting('carousel_seed_imported', '') == '1':
            return 0
    except Exception as e:
        print(f"seed media setting check skipped: {e}")

    # Если все слайды уже переведены на /media/, повторно 27 МБ не читаем.
    try:
        slides = get_all_slides()
        has_static = any(
            (s[4] or '').startswith('/static/carousel/')
            or (len(s) > 9 and (s[9] or '').startswith('/static/carousel/'))
            for s in slides
        )
        if not has_static:
            set_setting('carousel_seed_imported', '1')
            return 0
    except Exception as e:
        print(f"seed media check skipped: {e}")

    mapping = {}
    failed = 0
    seed_index = 0
    for name in os.listdir(CAROUSEL_FOLDER):
        path = os.path.join(CAROUSEL_FOLDER, name)
        if not os.path.isfile(path):
            continue
        mime_type = _media_mime(name)
        if not mime_type:
            continue
        seed_index += 1
        try:
            with open(path, 'rb') as f:
                data = f.read()
            preview = build_media_preview(data, mime_type)
            preview_data, preview_mime = preview if preview else (None, None)
            asset_id = create_media_asset(
                name, mime_type, data, 'seed',
                preview_data=preview_data, preview_mime=preview_mime,
                title=f'Фото {seed_index}',
            )
            if asset_id:
                mapping[f'/static/carousel/{name}'] = f'/media/{asset_id}'
            else:
                failed += 1
        except Exception as e:
            failed += 1
            print(f"seed media import skipped for {name}: {e}")
    updated = migrate_static_media_urls(mapping)
    if mapping and not failed:
        try:
            set_setting('carousel_seed_imported', '1')
        except Exception as e:
            print(f"seed media setting save skipped: {e}")
    return updated


def cleanup_missing_static_slides():
    """Убирает ссылки на статические файлы, которых уже нет на диске.

    Иначе в карусели остаётся битая картинка. Текст слайда сохраняется.
    """
    try:
        slides = get_all_slides()
    except Exception as e:
        print(f"cleanup static slides skipped: {e}")
        return 0
    cleared = 0
    for slide in slides:
        url = slide[4] or ''
        if not url.startswith('/static/carousel/'):
            continue
        name = os.path.basename(url.split('?', 1)[0])
        if not name or os.path.exists(os.path.join(CAROUSEL_FOLDER, name)):
            continue
        if clear_slide_media(slide[0]):
            cleared += 1
    return cleared


def ensure_media_previews():
    """Догенерирует превью для фото, загруженных до этой оптимизации."""
    try:
        assets = get_media_assets_without_previews()
    except Exception as e:
        print(f"media previews check skipped: {e}")
        return 0
    done = 0
    for asset_id, mime_type, data in assets:
        preview = build_media_preview(bytes(data), mime_type)
        if not preview:
            continue
        preview_data, preview_mime = preview
        if set_media_preview(asset_id, preview_data, preview_mime):
            done += 1
    return done


# Импортируем уже загруженные фото в БД при старте приложения.
try:
    import_carousel_seed()
    cleanup_missing_static_slides()
    ensure_media_previews()
except Exception as _media_seed_error:
    print(f"carousel seed import failed: {_media_seed_error}")


def increment_counter(counter_name):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO counters (name, value) VALUES (%s, 1)
            ON CONFLICT (name) DO UPDATE SET value = counters.value + 1
        """, (counter_name,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Error incrementing counter: {e}")


def get_counter_value(counter_name):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM counters WHERE name = %s", (counter_name,))
        result = cursor.fetchone()
        conn.close()
        return result[0] if result else 0
    except:
        return 0


def count_once(counter_name, session_key):
    if session_key not in session:
        session[session_key] = True
        increment_counter(counter_name)


def get_player_rank_data(linked_nickname):
    if not linked_nickname:
        return None
    total = get_total_rating()
    for idx, row in enumerate(total, start=1):
        if row[0] == linked_nickname:
            place = idx
            if place == 1:
                css = 'p1'; tier = 'Алмаз'; icon = '💎'
            elif place <= 3:
                css = 'p2'; tier = 'Золото'; icon = '🥇'
            elif place <= 6:
                css = 'p3'; tier = 'Серебро'; icon = '🥈'
            elif place <= 10:
                css = 'p4'; tier = 'Бронза'; icon = '🥉'
            elif place <= 50:
                css = 'p5'; tier = 'Сталь'; icon = '⚙️'
            else:
                css = 'stone'; tier = 'Камень'; icon = '🪨'
            return {
                'place': place,
                'css_class': css,
                'tier_label': tier,
                'icon': icon,
                'duel_points': row[1],
                'arcadia_points': row[2],
                'total_points': row[3],
                'events_points': row[5] if len(row) > 5 else 0,
                'bolt_bonus': row[4] if len(row) > 4 else 0,
                'bolt_count': row[5] if len(row) > 5 else 0,
            }
    return None


@app.context_processor
def inject_navigation_state():
    """Даёт шаблонам единый признак доступа к разделу «Штат».

    Ссылка на раздел показывается только авторизованным пользователям,
    у которых аккаунт привязан к нику в рейтинге.
    """
    user_id = session.get('user_id')
    linked = session.get('linked_nickname')
    if user_id and linked is None:
        user = get_user_by_id(user_id)
        linked = user[3] if user else None
        session['linked_nickname'] = linked or ''
    month = datetime.now().month
    if month not in (12, 1):
        holiday_greeting = ''
    elif current_language() == 'en':
        holiday_greeting = 'Happy New Year!'
    else:
        holiday_greeting = 'С наступающим Новым годом!' if month == 12 else 'С Новым годом!'
    return {
        'state_available': True,
        'holiday_greeting': holiday_greeting,
        'current_linked_nickname': linked or '',
        'admin_unread_applications': (
            count_unread_applications()
            if session.get('role') in ('admin', 'super_admin') and request.path.startswith('/admin')
            else 0
        ),
        'admin_recent_applications': (
            get_applications(5)
            if session.get('role') in ('admin', 'super_admin') and request.path.startswith('/admin')
            else []
        ),
    }


# ============================================================
# ГЛАВНАЯ
# ============================================================

@app.route('/favicon.ico')
def favicon_ico():
    # Старые страницы/браузеры всё ещё спрашивают /favicon.ico.
    return app.send_static_file('favicon.svg')


@app.route('/media/<int:asset_id>')
def media_file(asset_id):
    preview = get_media_asset_preview(asset_id)
    if preview:
        filename, data, mime_type, _size = preview
    else:
        asset = get_media_asset(asset_id)
        if not asset:
            return 'Файл не найден', 404
        _, filename, mime_type, data, _size, _created, _uploaded_by = asset
    response = Response(data, mimetype=mime_type)
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


RESPONSIVE_MEDIA_WIDTHS = (640, 960, 1280)


def _immutable_media_response(payload, mime_type):
    response = Response(payload, mimetype=mime_type)
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@app.route('/media/<int:asset_id>/w/<int:width>')
def media_file_width(asset_id, width):
    """Уменьшенная WebP-копия фото для srcset.

    Телефону не нужно качать картинку 1672 px там, где хватает 640 px.
    Копии складываются в /tmp и живут до передеплоя контейнера.
    """
    if width not in RESPONSIVE_MEDIA_WIDTHS:
        return media_file(asset_id)

    preview = get_media_asset_preview(asset_id)
    if preview:
        _filename, data, mime_type, _size = preview
    else:
        asset = get_media_asset(asset_id)
        if not asset:
            return 'Файл не найден', 404
        _filename, _original_name, mime_type, data, _size, _created, _uploaded_by = asset

    # GIF/SVG и видео не пережимаем: анимация или вектор важнее размера.
    if not mime_type.startswith('image/') or mime_type not in (
            'image/jpeg', 'image/png', 'image/webp'):
        return _immutable_media_response(data, mime_type)

    cache_dir = os.path.join(tempfile.gettempdir(), 'ehell-media-variants')
    try:
        os.makedirs(cache_dir, exist_ok=True)
    except OSError:
        return _immutable_media_response(data, mime_type)

    version = request.args.get('v') or str(_size or '0')
    cache_key = hashlib.sha256(str(version).encode('utf-8')).hexdigest()[:12]
    cache_path = os.path.join(cache_dir, f'{asset_id}-{width}-{cache_key}.webp')
    if os.path.exists(cache_path):
        try:
            with open(cache_path, 'rb') as cache_file:
                return _immutable_media_response(cache_file.read(), 'image/webp')
        except OSError:
            pass

    try:
        from PIL import Image, ImageOps
        image = Image.open(BytesIO(data))
        if getattr(image, 'is_animated', False):
            return _immutable_media_response(data, mime_type)
        image = ImageOps.exif_transpose(image)
        if image.width <= width:
            return _immutable_media_response(data, mime_type)
        target_height = max(1, round(image.height * width / image.width))
        resample = Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.LANCZOS
        image = image.resize((width, target_height), resample)
        if image.mode not in ('RGB', 'RGBA'):
            has_alpha = ('A' in image.getbands()) or ('transparency' in image.info)
            image = image.convert('RGBA' if has_alpha else 'RGB')
        output = BytesIO()
        image.save(output, 'WEBP', quality=82, method=4)
        payload = output.getvalue()
    except Exception as exc:
        print(f'media resize error: {exc}')
        return _immutable_media_response(data, mime_type)

    temp_path = f'{cache_path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with open(temp_path, 'wb') as cache_file:
            cache_file.write(payload)
        os.replace(temp_path, cache_path)
    except OSError:
        try:
            os.remove(temp_path)
        except OSError:
            pass
    return _immutable_media_response(payload, 'image/webp')


@app.route('/media/<int:asset_id>/original')
def media_file_original(asset_id):
    asset = get_media_asset(asset_id)
    if not asset:
        return 'Файл не найден', 404
    _, filename, mime_type, data, _size, _created, _uploaded_by = asset
    response = Response(data, mimetype=mime_type)
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@app.errorhandler(413)
def file_too_large(_error):
    flash('Суммарный размер файлов больше 64 МБ. Загрузите файлы меньшими частями.')
    return redirect(url_for('admin_media'))


@app.route('/')
def index():
    count_once('visits', 'counted_visit')
    slides = get_all_slides(only_active=True)
    rating_types = get_all_rating_types()
    return render_template('index.html', slides=slides, rating_types=rating_types)


# ============================================================
# РЕЙТИНГИ
# ============================================================

@app.route('/rating/apples')
def rating_apples():
    count_once('visits', 'counted_visit')
    rows = get_apples_ranking()
    total_apples = sum(row[1] for row in rows)
    return render_template(
        'rating_apples.html',
        rating_type='apples',
        rows=rows,
        total_apples=total_apples,
    )


@app.route('/rating/<rating_type>')
def rating_view(rating_type):
    count_once('visits', 'counted_visit')
    rating_types = get_all_rating_types()
    rt_ids = [rt['id'] for rt in rating_types]
    if rating_type not in rt_ids:
        return redirect(url_for('rating_view', rating_type='total'))

    display_name = get_rating_display_name(rating_type)

    if rating_type == 'total':
        rating_data = get_total_rating()
    elif rating_type == 'events':
        rating_data = get_events_rating()
    else:
        rating_data = get_latest_rating(rating_type)

    # Для общего рейтинга подсказываем, в каком разделе у игрока есть история:
    # иначе ссылка на график вела в «пустой» раздел и выдавала «Игрок не найден».
    chart_types = {}
    if rating_type == 'total':
        duel_nicks = get_nicknames_with_history('duel')
        arcadia_nicks = get_nicknames_with_history('arcadia')
        events_nicks = {row[0] for row in get_events_rating()}
        for row in rating_data:
            nick = row[0]
            if nick in duel_nicks:
                chart_types[nick] = 'duel'
            elif nick in arcadia_nicks:
                chart_types[nick] = 'arcadia'
            elif nick in events_nicks:
                chart_types[nick] = 'events'

    apples_map = {}
    squads_map = {}
    my_apples_left = 0
    is_logged_player = False
    my_linked_nickname = None
    all_duel_players = []
    all_arcadia_players = []

    if rating_type == 'total':
        apples_map = get_apples_received_map()

        if session.get('user_id'):
            user = get_user_by_id(session['user_id'])
            if user and user[3]:
                is_logged_player = True
                my_linked_nickname = user[3]
                squads_map = get_squads_by_nickname_map()
                given = get_apples_given_this_week(session['user_id'])
                my_apples_left = max(0, APPLES_PER_WEEK - given)

        if session.get('role') in ('admin', 'super_admin'):
            all_duel_players = get_all_duel_players_with_points()
            all_arcadia_players = get_all_arcadia_players_with_points()

    tooltip_text = get_setting('rating_tooltip_text', '')

    last_update_date = None
    if rating_type in ('duel', 'arcadia'):
        last_update_date = get_last_update_date(rating_type)

    return render_template('rating.html',
                           rating=rating_data,
                           rating_type=rating_type,
                           display_name=display_name,
                           rating_types=rating_types,
                           apples_map=apples_map,
                           squads_map=squads_map,
                           my_apples_left=my_apples_left,
                           is_logged_player=is_logged_player,
                           my_linked_nickname=my_linked_nickname,
                           tooltip_text=tooltip_text,
                           apples_per_week=APPLES_PER_WEEK,
                           last_update_date=last_update_date,
                           chart_types=chart_types,
                           all_duel_players=all_duel_players,
                           all_arcadia_players=all_arcadia_players)


@app.route('/merge-player', methods=['POST'])
@app.route('/associate-player', methods=['POST'])  # старый адрес для совместимости
@admin_required
def merge_player_route():
    data = request.get_json() or {}
    target = (data.get('target') or '').strip()
    duel_nicks = data.get('duel_nicks') or []
    arcadia_nicks = data.get('arcadia_nicks') or []

    if not target:
        return jsonify({'success': False, 'error': 'Не указан игрок.'}), 400

    ok, msg = associate_players(target, duel_nicks, arcadia_nicks, session.get('username', ''))
    if ok:
        increment_counter('admin_actions')
        return jsonify({'success': True, 'message': msg})
    else:
        return jsonify({'success': False, 'error': msg}), 400


@app.route('/give-apple', methods=['POST'])
def give_apple_route():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите, чтобы дарить яблоки.'}), 401

    user = get_user_by_id(session['user_id'])
    if not user:
        return jsonify({'success': False, 'error': 'Пользователь не найден.'}), 401
    if not user[3]:
        return jsonify({'success': False, 'error': 'Сначала привяжите себя к нику.'}), 403

    to_nickname = (request.json or {}).get('nickname', '').strip()
    if not to_nickname:
        return jsonify({'success': False, 'error': 'Не указан ник.'}), 400

    ok, message, remaining = give_apple(session['user_id'], to_nickname)
    if ok:
        total_received = get_apples_received_for(to_nickname)
        return jsonify({
            'success': True,
            'message': message,
            'remaining': remaining,
            'received': total_received
        })
    else:
        return jsonify({'success': False, 'error': message}), 400


@app.route('/player/<rating_type>/<nickname>')
def player_profile(rating_type, nickname):
    rating_types = get_all_rating_types()
    rt_ids = [rt['id'] for rt in rating_types]
    if rating_type not in rt_ids:
        return redirect(url_for('index'))

    if rating_type == 'total':
        history = get_total_player_history(nickname)
        avg_data = get_total_average_history()
        series_label = f'{nickname} — сумма Дуэли, Аркадии и болтиков'
    elif rating_type == 'events':
        history = get_events_player_history(nickname)
        avg_data = []
        series_label = f'{nickname} — золотые болтики'
    else:
        history = get_player_history(rating_type, nickname)
        avg_data = get_average_history(rating_type)
        series_label = nickname

    if not history:
        flash('У этого игрока пока нет истории замеров.')
        return redirect(url_for('rating_view', rating_type=rating_type))

    count_once('chart_views', f'chart_viewed_{rating_type}_{nickname}')

    dates = [row[0] for row in history]
    points = [row[1] for row in history]

    # Болтики дают бонус к общему рейтингу с момента вручения.
    if rating_type == 'total':
        bolt_history = get_bolt_bonus_history(nickname)
        if bolt_history:
            bonus = 0
            bolt_index = 0
            for i, day in enumerate(dates):
                day_key = str(day)[:10]
                while (bolt_index < len(bolt_history)
                       and str(bolt_history[bolt_index][0])[:10] <= day_key):
                    bonus += int(bolt_history[bolt_index][1] or 0)
                    bolt_index += 1
                points[i] = int(points[i] or 0) + bonus
            # Показываем последний подарок, даже если после него не было замеров.
            if bolt_index < len(bolt_history):
                last_day = str(bolt_history[-1][0])[:10]
                dates.append(last_day)
                points.append(int(points[-1] or 0) + sum(
                    int(b[1] or 0) for b in bolt_history[bolt_index:]
                ))

    avg_by_date = {str(row[0]): round(row[1], 1) for row in avg_data}
    # Выравниваем среднее по датам игрока, иначе линии на графике
    # рисовались по разным неделям и не совпадали.
    avg_points = [avg_by_date.get(str(d)) for d in dates]
    if rating_type == 'events':
        avg_points = []

    display_name = get_rating_display_name(rating_type)

    return render_template('player.html',
                           nickname=nickname,
                           rating_type=rating_type,
                           display_name=display_name,
                           series_label=series_label,
                           dates=dates, points=points,
                           avg_dates=[row[0] for row in avg_data],
                           avg_points=avg_points)


# ============================================================
# ВХОД / ВЫХОД
# ============================================================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        login_ = request.form.get('login', '').strip()
        password = request.form.get('password', '')
        if not login_ or not password:
            flash('Заполните все поля!')
            return redirect(url_for('login'))
        row = check_user(login_, password)
        if row:
            session['user_id'] = row[0]
            session['username'] = row[1]
            session['role'] = row[2]
            user = get_user_by_id(row[0])
            session['linked_nickname'] = (user[3] if user and user[3] else '')
            session['alliance'] = (user[11] if user and len(user) > 11 and user[11] else '')
            touch_user_last_login(row[0])
            session['last_login_synced'] = True
            return redirect(url_for('index'))
        else:
            flash('Неверный логин или пароль!')
            return redirect(url_for('login'))
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


# ============================================================
# РЕГИСТРАЦИЯ
# ============================================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('user_id'):
        user = get_user_by_id(session['user_id'])
        return redirect(url_for('cabinet') if user and user[3] else url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        password2 = request.form.get('password2', '')
        alliance = request.form.get('alliance', '').strip().upper()
        action = request.form.get('action', 'hel')

        if action == 'cancel':
            return redirect(url_for('index'))

        if not username or not password:
            flash('Заполните все поля!')
            return redirect(url_for('register'))
        if password != password2:
            flash('Пароли не совпадают!')
            return redirect(url_for('register'))
        if len(username) < 2:
            flash('Логин не короче 2 символов!')
            return redirect(url_for('register'))
        if len(password) < 4:
            flash('Пароль не короче 4 символов!')
            return redirect(url_for('register'))
        if not re.fullmatch(r'[A-Za-z]{3}', alliance or ''):
            flash('Аббревиатура союза должна состоять ровно из 3 латинских букв, например HEL.')
            return redirect(url_for('register'))
        if action == 'hel' and alliance.upper() != 'HEL':
            flash('Для входа как игрок HEL укажите аббревиатуру HEL или выберите «другой союз».')
            return redirect(url_for('register'))
        if action != 'hel' and alliance.upper() == 'HEL':
            flash('Чтобы привязаться к HEL, нажмите «Продолжить как игрок HEL».')
            return redirect(url_for('register'))
        if action != 'hel' and action != 'other':
            action = 'hel'

        new_id = register_user(username, password, alliance)
        if not new_id:
            flash('Такой логин уже занят!')
            return redirect(url_for('register'))

        session['user_id'] = new_id
        session['username'] = username
        session['role'] = 'player'
        session['linked_nickname'] = ''
        session['alliance'] = alliance
        if action == 'hel':
            flash('Аккаунт создан! Теперь выберите себя в списке рейтинга.')
            return redirect(url_for('register_link'))
        flash(f'Аккаунт создан! Вы вошли как игрок союза {alliance}.')
        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/register/link', methods=['GET', 'POST'])
def register_link():
    if not session.get('user_id'):
        return redirect(url_for('register'))

    user = get_user_by_id(session['user_id'])
    if not user:
        session.clear()
        return redirect(url_for('register'))

    if user[3]:
        return redirect(url_for('cabinet'))

    if request.method == 'POST':
        nickname = request.form.get('nickname', '').strip()
        if not nickname:
            flash('Выберите себя в списке!')
            return redirect(url_for('register_link'))

        linked = get_linked_nicknames()
        if nickname in linked:
            flash('Этот ник уже привязан к другому аккаунту.')
            return redirect(url_for('register_link'))

        if link_user_nickname(session['user_id'], nickname):
            session['linked_nickname'] = nickname
            flash(f'Отлично! Вы привязаны к нику «{nickname}».')
            return redirect(url_for('cabinet'))
        else:
            flash('Ошибка при привязке. Попробуйте ещё раз.')
            return redirect(url_for('register_link'))

    all_nicks = [row[0] for row in get_total_rating()]
    linked = get_linked_nicknames()
    available = [n for n in all_nicks if n not in linked]

    return render_template('register_link.html',
                           username=user[1],
                           available=available)


# ============================================================
# ЛИЧНЫЙ КАБИНЕТ
# ============================================================

@app.route('/cabinet')
@linked_required
def cabinet():
    user = get_user_by_id(session['user_id'])
    if not user:
        session.clear()
        return redirect(url_for('login'))

    user_id, username, _pwd, linked_nickname, role, created_at = user[0:6]
    squads = list(user[6:11]) if len(user) >= 11 else [None]*5
    alliance = user[11] if len(user) > 11 else ''

    preview = request.args.get('preview', '').strip()
    rank_data = get_player_rank_data(linked_nickname) if linked_nickname else None
    session['linked_nickname'] = linked_nickname or ''

    # Ссылки на графики показываем только там, где у игрока есть история,
    # иначе переход выдавал «Игрок не найден».
    has_duel_history = bool(linked_nickname and get_player_history('duel', linked_nickname))
    has_arcadia_history = bool(linked_nickname and get_player_history('arcadia', linked_nickname))

    preview_options = [
        {'key': 'current', 'label': 'Текущий рейтинг'},
        {'key': 'stone',   'label': 'Камень'},
        {'key': 'p5',      'label': 'Сталь'},
        {'key': 'p4',      'label': 'Бронза'},
        {'key': 'p3',      'label': 'Серебро'},
        {'key': 'p2',      'label': 'Золото'},
        {'key': 'p1',      'label': 'Алмаз'},
    ]
    preview_labels = {
        'current': ('Текущий рейтинг', None),
        'stone':   ('Камень',   '🪨'),
        'p5':      ('Сталь',    '⚙️'),
        'p4':      ('Бронза',   '🥉'),
        'p3':      ('Серебро',  '🥈'),
        'p2':      ('Золото',   '🥇'),
        'p1':      ('Алмаз',    '💎'),
    }

    if is_super_admin() and preview and preview in preview_labels:
        lbl, ic = preview_labels[preview]
        if preview == 'current':
            preview_active = 'current'
        else:
            preview_active = preview
            if rank_data:
                rank_data = dict(rank_data)
                rank_data['css_class'] = preview
                rank_data['tier_label'] = lbl
                rank_data['icon'] = ic
            else:
                rank_data = {
                    'place': '—',
                    'css_class': preview,
                    'tier_label': lbl,
                    'icon': ic,
                    'duel_points': 0,
                    'arcadia_points': 0,
                    'total_points': 0,
                    'events_points': 0,
                }
    else:
        preview_active = 'current'

    display_name = linked_nickname if linked_nickname else username

    given_this_week = get_apples_given_this_week(user_id)
    apples_left = max(0, APPLES_PER_WEEK - given_this_week)
    apples_received = get_apples_received_for(linked_nickname) if linked_nickname else 0
    apple_givers = get_apple_givers_for(linked_nickname) if linked_nickname else []
    bolts_received, bolts_bonus = get_gold_bolts_summary(linked_nickname) if linked_nickname else (0, 0)
    bolt_givers = get_gold_bolt_givers_for(linked_nickname) if linked_nickname else []

    all_maps = get_state_maps_for_user(user_id)
    owned_maps = [m for m in all_maps if m.get('owner_user_id') == user_id]
    shared_maps = [m for m in all_maps if m.get('owner_user_id') != user_id]
    for m in owned_maps:
        m['access_users'] = get_state_map_access_details(m['id'])

    return render_template('cabinet.html',
                           player={
                               'id': user_id,
                               'username': username,
                               'linked_nickname': linked_nickname,
                               'role': role,
                               'created_at': created_at,
                               'alliance': alliance,
                           },
                           squads=squads,
                           display_name=display_name,
                           rank_data=rank_data,
                           has_duel_history=has_duel_history,
                           has_arcadia_history=has_arcadia_history,
                           is_admin=is_admin(),
                           is_super_admin=is_super_admin(),
                           preview_options=preview_options,
                           preview_active=preview_active,
                           apples_left=apples_left,
                           apples_received=apples_received,
                           apple_givers=apple_givers,
                           apples_per_week=APPLES_PER_WEEK,
                           bolts_received=bolts_received,
                           bolts_bonus=bolts_bonus,
                           bolt_givers=bolt_givers,
                           my_maps=all_maps,
                           owned_maps=owned_maps,
                           shared_maps=shared_maps,
                           memo_slides=MEMO_SLIDES)


@app.route('/cabinet/save-squads', methods=['POST'])
@linked_required
def cabinet_save_squads():
    user_id = session['user_id']

    raw_values = []
    for i in range(1, 6):
        raw_values.append(request.form.get(f'squad_{i}', ''))

    parsed = []
    error = False
    for raw in raw_values:
        p = _parse_squad(raw)
        if p == 'err':
            error = True
            break
        parsed.append(p)

    if error:
        flash('Введите цифры в формате 100,00 (например, 103,5 или 103.5)')
        return redirect(url_for('cabinet'))

    if update_user_squads(user_id, parsed):
        flash('Боевая мощь отрядов сохранена!')
    else:
        flash('Ошибка при сохранении.')
    return redirect(url_for('cabinet'))


# ============================================================
# РЕЗЕРВУАР: ЗАПИСЬ НА ИГРУ И КАРТА
# ============================================================

RESERVOIR_GROUP_COLORS = {
    'sujetolog': '#c7a27c',
    'luzhi': '#9fb7b5',
    'reserve': '#b3a3a8',
    'team1': '#c98f86',
    'team2': '#a8b89a',
    'team3': '#a9a6c4',
    'team4': '#d1b48c',
}
RESERVOIR_GROUP_TITLES = {
    'sujetolog': 'Суетолог',
    'luzhi': 'Лужи',
    'reserve': 'Резерв',
    'team1': 'Команда 1',
    'team2': 'Команда 2',
    'team3': 'Команда 3',
    'team4': 'Команда 4',
}
RESERVOIR_GROUP_POSITIONS = {
    'sujetolog': (20, 20, 170, 76),
    'luzhi': (20, 108, 170, 120),
    'reserve': (20, 240, 170, 150),
    'team1': (580, 20, 170, 88),
    'team2': (580, 120, 170, 88),
    'team3': (580, 220, 170, 88),
    'team4': (580, 320, 170, 88),
}


def _now_msk():
    """Текущее время по Москве (UTC+3) без tzinfo."""
    return datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=3))).replace(tzinfo=None)


def reservoir_signup_deadline(game_date):
    """Приём заявок закрывается в пятницу в 18:00 перед воскресной игрой."""
    try:
        game = datetime.strptime(game_date, '%Y-%m-%d')
    except (TypeError, ValueError):
        return None
    friday = game - timedelta(days=2)
    return friday.replace(hour=18, minute=0, second=0, microsecond=0)


def reservoir_signups_open(now=None):
    now = now or _now_msk()
    game_date = reservoir_game_date(now)
    deadline = reservoir_signup_deadline(game_date)
    if not deadline:
        return True
    # Новый приём заявок открывается в понедельник в 01:00, когда список обнуляется.
    cycle_start = (deadline - timedelta(days=4)).replace(hour=1, minute=0, second=0, microsecond=0)
    return cycle_start <= now <= deadline


def _reservoir_bm(value):
    if value is None:
        return None
    text = str(value).strip().replace(',', '.')
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def reservoir_auto_assignments(game_date, signups=None, include_special=True, team_count=4):
    """Считает распределение заявок по группам.

    Играют максимум 30 человек (по БМ), в резерве — максимум 10.
    При include_special=True (основной HEL): суетолог и лужи.
    При include_special=False (копии союзов): только команды и резерв.
    team_count — сколько команд на карте союза (1–10).
    """
    team_count = max(1, min(10, int(team_count or 4)))
    signups = signups if signups is not None else get_reservoir_signups(game_date)
    players = []
    for row in signups:
        nickname = row[4] or row[3] or 'Игрок'
        players.append({
            'user_id': row[1],
            'nickname': nickname,
            'created_at': row[2] or '',
            'bm': _reservoir_bm(row[5]),
            'many_tp': (row[6] or '').lower(),
            'reserve': bool(row[7]),
        })
    players.sort(key=lambda p: p['created_at'])
    players.sort(key=lambda p: p['bm'] if p['bm'] is not None else float('-inf'), reverse=True)

    groups = {key: [] for key in RESERVOIR_GROUP_COLORS}
    for number in range(5, team_count + 1):
        groups['team%d' % number] = []
    used = set()

    reserve_chosen = [p for p in players if p['reserve']]
    non_reserve = [p for p in players if not p['reserve']]
    playing_pool = non_reserve[:30]
    overflow = non_reserve[30:40]

    reserve_pool = reserve_chosen + overflow
    reserve_pool.sort(key=lambda p: p['bm'] if p['bm'] is not None else float('-inf'), reverse=True)
    for player in reserve_pool[:10]:
        groups['reserve'].append(player)
        used.add(player['user_id'])

    many = [p for p in playing_pool if p['many_tp'] == 'yes' and p['user_id'] not in used] if include_special else []

    if include_special and many:
        groups['sujetolog'].append(many[0])
        used.add(many[0]['user_id'])
        # В лужи идут игроки с телепортами и самым маленьким БМ.
        luzhi_candidates = [p for p in many[1:] if p['user_id'] not in used]
        luzhi_candidates.sort(key=lambda p: (p['bm'] is None, p['bm'] if p['bm'] is not None else 0))
        for player in luzhi_candidates[:4]:
            groups['luzhi'].append(player)
            used.add(player['user_id'])
    elif include_special:
        # Если никто не выбрал «много телепортов»: суетолог — лучший по БМ,
        # а в лужи идут игроки с самым маленьким БМ.
        candidates = [p for p in playing_pool if p['user_id'] not in used]
        if candidates:
            groups['sujetolog'].append(candidates[0])
            used.add(candidates[0]['user_id'])
            lowest = [p for p in candidates if p['user_id'] not in used]
            lowest.sort(key=lambda p: (p['bm'] is None, p['bm'] if p['bm'] is not None else 0))
            for player in lowest[:4]:
                groups['luzhi'].append(player)
                used.add(player['user_id'])

    remaining = [p for p in playing_pool if p['user_id'] not in used]
    for index, player in enumerate(remaining):
        groups['team%d' % (index % team_count + 1)].append(player)

    return groups, bool(players)


def _reservoir_note_group(note):
    group = (note.get('group') or '').strip()
    if group in RESERVOIR_GROUP_COLORS:
        return group
    title = (note.get('title') or '').lower()
    if 'суетолог' in title:
        return 'sujetolog'
    if 'луж' in title:
        return 'luzhi'
    if 'резерв' in title:
        return 'reserve'
    match = re.search(r'команд\w*\s*(10|[1-9])', title)
    if match:
        return 'team' + match.group(1)
    return ''


def apply_reservoir_groups(notes, groups, has_players):
    """Раскладывает игроков по существующим табличкам карты."""
    assigned = {}
    for note in notes:
        group = _reservoir_note_group(note)
        if group and group not in assigned:
            assigned[group] = note

    team_order = sorted([g for g in groups if g.startswith('team')],
                        key=lambda g: int(g[4:]) if g[4:].isdigit() else 99)
    fallback_order = team_order + [g for g in ('reserve', 'sujetolog', 'luzhi') if g in groups]
    unfilled = [g for g in fallback_order if g not in assigned]
    for note in notes:
        if note in assigned.values():
            continue
        if not unfilled:
            break
        assigned[unfilled.pop(0)] = note

    for group in groups:
        note = assigned.get(group)
        if not note:
            continue
        players = groups.get(group) or []
        note['text'] = ', '.join(p['nickname'] for p in players) if has_players else ''
        if players:
            needed = 46 + len(players) * 15
            note['h'] = max(float(note.get('h') or 70), min(320, needed))
    return notes


def maybe_auto_distribute_reservoir(game_date, force=False):
    """Пересчитывает и записывает распределение в существующие таблички карты."""
    state = get_reservoir_auto_state()
    if not isinstance(state, dict):
        state = {}
    if state.get('week_key') != game_date:
        state = {
            'week_key': game_date, 'disabled': False, 'last_run': '', 'signature': '',
            'compact_v': state.get('compact_v', 0),
        }

    data = get_reservoir_map_data()
    notes = data.get('notes') or []

    # Убираем таблички, которые создало автораспределение раньше:
    # дальше используем только те, что уже были на карте.
    cleaned = [n for n in notes if not str(n.get('id') or '').startswith('auto-')]
    if len(cleaned) != len(notes):
        notes = cleaned
        data['notes'] = notes
        save_reservoir_map_data(data)

    if state.get('compact_v') != 1:
        for note in notes:
            note['w'] = max(110, round(float(note.get('w') or 150) * 0.8))
            note['h'] = max(50, round(float(note.get('h') or 60) * 0.8))
        data['notes'] = notes
        save_reservoir_map_data(data)
        state['compact_v'] = 1
        save_reservoir_auto_state(state)

    if state.get('disabled'):
        return False

    signups = get_reservoir_signups(game_date)
    signature = 'v4|' + '|'.join(
        '%s:%s:%s:%s' % (row[1], row[6] or '', row[7] or 0, row[5] or '')
        for row in signups
    )
    last_run = state.get('last_run') or ''
    if not force and state.get('signature') == signature and last_run:
        try:
            last_dt = datetime.strptime(last_run[:19], '%Y-%m-%d %H:%M:%S')
            if (datetime.now() - last_dt).total_seconds() < 2 * 60 * 60:
                return False
        except ValueError:
            pass

    groups, has_players = reservoir_auto_assignments(game_date, signups)

    notes = apply_reservoir_groups(notes, groups, has_players)

    data['notes'] = notes
    save_reservoir_map_data(data)

    state['last_run'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    state['week_key'] = game_date
    state['signature'] = signature
    save_reservoir_auto_state(state)
    return True


def disable_auto_distribution():
    game_date = reservoir_game_date(_now_msk())
    state = get_reservoir_auto_state()
    if not isinstance(state, dict):
        state = {}
    state['week_key'] = game_date
    state['disabled'] = True
    save_reservoir_auto_state(state)


@app.route('/reservoir')
@login_required
def reservoir():
    user = get_user_by_id(session['user_id'])
    if not user:
        session.clear()
        return redirect(url_for('login'))
    linked_nickname = user[3] or ''
    user_alliance = ((user[11] if len(user) > 11 else '') or '').upper()

    # Если у пользователя уже есть свой союз — открываем именно его копию.
    user_id = session['user_id']
    owned = [
        a for a in list_alliances()
        if user_id in (a.get('owner_user_id'), a.get('admin_user_id'))
        and (a.get('abbr') or '').upper() != 'HEL'
    ]
    owned.sort(key=lambda a: a.get('id') or 0)
    target_alliance = owned[-1] if owned else None
    if not target_alliance and user_alliance and user_alliance != 'HEL':
        target_alliance = get_alliance_by_abbr(user_alliance)
    if target_alliance:
        return redirect(url_for('reservoir_alliance', abbr=target_alliance['abbr']))

    if not linked_nickname:
        game_date = reservoir_game_date(_now_msk())
        deadline = reservoir_signup_deadline(game_date)
        return render_template(
            'reservoir.html',
            res_scope='empty',
            res_empty=True,
            is_hel_member=False,
            res_alliance=None,
            res_signup_url='',
            res_cancel_url='',
            res_map_save_url='',
            res_can_edit=False,
            distribution=[],
            game_date=game_date,
            signups=[],
            my_signup=False,
            signup_open=False,
            signup_deadline=deadline.strftime('%d.%m %H:%M') if deadline else '',
            is_linked=False,
            linked_nickname='',
            is_admin=False,
            auto_disabled=False,
            auto_last_run='',
            map_json=json.dumps({'blocks': {}, 'notes': []}, ensure_ascii=False),
        )
    session['linked_nickname'] = linked_nickname
    game_date = reservoir_game_date(_now_msk())
    clear_old_reservoir_signups(game_date)
    maybe_auto_distribute_reservoir(game_date)
    auto_state = get_reservoir_auto_state() or {}
    deadline = reservoir_signup_deadline(game_date)
    signups = get_reservoir_signups(game_date)
    groups, _has_players = reservoir_auto_assignments(game_date, signups)
    return render_template(
        'reservoir.html',
        res_scope='main',
        res_alliance=None,
        is_hel_member=(user_alliance == 'HEL'),
        res_signup_url=url_for('reservoir_signup'),
        res_cancel_url=url_for('reservoir_cancel'),
        res_map_save_url=url_for('reservoir_map_save'),
        res_can_edit=is_admin(),
        distribution=alliance_distribution_payload(groups) if is_admin() else [],
        game_date=game_date,
        signups=signups,
        my_signup=has_reservoir_signup(game_date, session['user_id']),
        signup_open=reservoir_signups_open(),
        signup_deadline=deadline.strftime('%d.%m %H:%M') if deadline else '',
        is_linked=bool(linked_nickname),
        linked_nickname=linked_nickname,
        is_admin=is_admin(),
        auto_disabled=bool(auto_state.get('disabled')),
        auto_last_run=auto_state.get('last_run') or '',
        map_json=json.dumps(get_reservoir_map_data(), ensure_ascii=False),
    )


@app.route('/reservoir/signup', methods=['POST'])
@linked_required
def reservoir_signup():
    game_date = reservoir_game_date(_now_msk())
    if not reservoir_signups_open():
        flash('Приём заявок на эту игру закрыт. Новые заявки — после обнуления в понедельник.')
        return redirect(url_for('reservoir'))
    answer = (request.form.get('answer') or '').strip().lower()
    if answer == 'many_no':
        many_tp, reserve = 'no', 0
    elif answer == 'reserve':
        many_tp, reserve = '', 1
    else:
        many_tp, reserve = 'yes', 0
    add_reservoir_signup(game_date, session['user_id'], many_tp, reserve)
    maybe_auto_distribute_reservoir(game_date, force=True)
    flash('Заявка на игру сохранена.')
    return redirect(url_for('reservoir'))


@app.route('/reservoir/cancel', methods=['POST'])
@linked_required
def reservoir_cancel():
    game_date = reservoir_game_date(_now_msk())
    remove_reservoir_signup(game_date, session['user_id'])
    maybe_auto_distribute_reservoir(game_date, force=True)
    flash('Заявка отменена.')
    return redirect(url_for('reservoir'))


def _clean_reservoir_map_payload(data):
    """Проверяет и чистит данные карты Резервуара."""
    if not isinstance(data, dict):
        return None, 'Некорректные данные карты.'
    blocks = data.get('blocks')
    notes = data.get('notes')
    if not isinstance(blocks, dict) or not isinstance(notes, list):
        return None, 'Некорректные данные карты.'
    if len(notes) > 200:
        return None, 'Слишком много заметок.'
    clean_blocks = {}
    for key, value in blocks.items():
        if not str(key).isdigit() or not isinstance(value, dict):
            continue
        clean_blocks[str(key)] = {
            'icon': str(value.get('icon') or '')[:40],
            'text': str(value.get('text') or '')[:80],
            'color': str(value.get('color') or '')[:20],
        }
    clean_notes = []
    for note in notes[:200]:
        if not isinstance(note, dict):
            continue
        try:
            x = round(float(note.get('x', 40)), 1)
            y = round(float(note.get('y', 40)), 1)
            w = round(float(note.get('w', 190)), 1)
            h = round(float(note.get('h', 70)), 1)
        except (TypeError, ValueError):
            x, y, w, h = 40.0, 40.0, 190.0, 70.0
        raw_targets = note.get('targets')
        targets = []
        if isinstance(raw_targets, list):
            for value in raw_targets[:20]:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
                if 0 <= value <= 300 and value not in targets:
                    targets.append(value)
        if not targets:
            legacy_target = note.get('target', '')
            try:
                legacy_target = int(legacy_target)
            except (TypeError, ValueError):
                legacy_target = None
            if legacy_target is not None and 0 <= legacy_target <= 300:
                targets = [legacy_target]
        clean_notes.append({
            'id': str(note.get('id') or '')[:40],
            'title': str(note.get('title') or '')[:40],
            'text': str(note.get('text') or '')[:2000],
            'color': str(note.get('color') or '')[:20],
            'target': str(targets[0]) if targets else '',
            'targets': targets,
            'group': str(note.get('group') or '')[:20],
            'x': max(0, min(760, x)),
            'y': max(0, min(500, y)),
            'w': max(120, min(420, w)),
            'h': max(50, min(320, h)),
        })
    return {'blocks': clean_blocks, 'notes': clean_notes}, None


@app.route('/reservoir/map/save', methods=['POST'])
@admin_required
def reservoir_map_save():
    clean, error = _clean_reservoir_map_payload(request.get_json(silent=True))
    if error:
        return jsonify({'success': False, 'error': error}), 400
    if not save_reservoir_map_data(clean):
        return jsonify({'success': False, 'error': 'Не удалось сохранить карту.'}), 500
    disable_auto_distribution()
    return jsonify({'success': True})


# ============================================================
# СОЮЗЫ: КОПИИ РАЗДЕЛА «РЕЗЕРВУАР»
# ============================================================

def can_edit_alliance(alliance):
    user_id = session.get('user_id')
    if not user_id or not alliance:
        return False
    return user_id in (alliance.get('admin_user_id'), alliance.get('owner_user_id'))


def can_view_alliance(alliance):
    """Копию союза видят только его участники и админ/создатель."""
    user_id = session.get('user_id')
    if not user_id or not alliance:
        return False
    if user_id in (alliance.get('admin_user_id'), alliance.get('owner_user_id')):
        return True
    user = get_user_by_id(user_id)
    if not user:
        return False
    user_alliance = (user[11] if len(user) > 11 else '') or ''
    return user_alliance.upper() == (alliance.get('abbr') or '').upper()


def normalize_alliance_notes(notes):
    """В копиях союзов нет суетолога и луж: такие таблички становятся командами."""
    team_numbers = []
    for note in notes:
        group = _reservoir_note_group(note)
        if group.startswith('team') and group[4:].isdigit():
            team_numbers.append(int(group[4:]))
    next_number = (max(team_numbers) if team_numbers else 0) + 1
    changed = False
    for note in notes:
        group = _reservoir_note_group(note)
        if group in ('sujetolog', 'luzhi'):
            note['group'] = 'team%d' % next_number
            note['title'] = 'Команда %d' % next_number
            next_number += 1
            changed = True
    return notes, changed


def alliance_team_count(notes):
    numbers = []
    for note in notes:
        group = _reservoir_note_group(note)
        if group.startswith('team') and group[4:].isdigit():
            numbers.append(int(group[4:]))
    if not numbers:
        return 4
    return max(1, min(10, max(numbers)))


def alliance_default_notes():
    notes = []
    for group in ('team1', 'team2', 'team3', 'team4', 'reserve'):
        color = RESERVOIR_GROUP_COLORS[group]
        x, y, w, h = RESERVOIR_GROUP_POSITIONS[group]
        notes.append({
            'id': 'auto-' + group,
            'title': RESERVOIR_GROUP_TITLES[group],
            'text': '',
            'color': color,
            'target': '',
            'group': group,
            'x': x, 'y': y, 'w': w, 'h': h,
        })
    return notes


def maybe_auto_distribute_alliance(alliance, game_date, force=False):
    """Автораспределение для копии союза."""
    alliance_id = alliance['id']
    state = get_alliance_auto_state(alliance_id)
    if not isinstance(state, dict):
        state = {}
    if state.get('week_key') != game_date:
        state = {
            'week_key': game_date, 'disabled': False, 'last_run': '', 'signature': '',
            'compact_v': state.get('compact_v', 0),
        }

    data = get_alliance_map_data(alliance_id)
    notes = data.get('notes') or []
    created_defaults = False
    if not notes:
        notes = alliance_default_notes()
        created_defaults = True
    notes, renamed_specials = normalize_alliance_notes(notes)

    blocks_seeded = False
    if not data.get('blocks'):
        base_blocks = get_reservoir_map_data().get('blocks') or {}
        if base_blocks:
            data['blocks'] = json.loads(json.dumps(base_blocks, ensure_ascii=False))
            blocks_seeded = True

    if created_defaults or renamed_specials or blocks_seeded:
        data['notes'] = notes
        save_alliance_map_data(alliance_id, data)

    if state.get('compact_v') != 1:
        for note in notes:
            note['w'] = max(110, round(float(note.get('w') or 150) * 0.8))
            note['h'] = max(50, round(float(note.get('h') or 60) * 0.8))
        data['notes'] = notes
        save_alliance_map_data(alliance_id, data)
        state['compact_v'] = 1
        save_alliance_auto_state(alliance_id, state)

    if state.get('disabled'):
        return False

    signups = get_alliance_signups(alliance_id, game_date)
    signature = 'a3|' + '|'.join(
        '%s:%s:%s:%s' % (row[1], row[6] or '', row[7] or 0, row[5] or '')
        for row in signups
    )
    last_run = state.get('last_run') or ''
    if not force and state.get('signature') == signature and last_run:
        try:
            last_dt = datetime.strptime(last_run[:19], '%Y-%m-%d %H:%M:%S')
            if (datetime.now() - last_dt).total_seconds() < 2 * 60 * 60:
                return False
        except ValueError:
            pass

    team_count = alliance_team_count(notes)
    groups, has_players = reservoir_auto_assignments(
        game_date, signups, include_special=False, team_count=team_count)
    notes = apply_reservoir_groups(notes, groups, has_players)
    data['notes'] = notes
    save_alliance_map_data(alliance_id, data)

    state['last_run'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    state['week_key'] = game_date
    state['signature'] = signature
    save_alliance_auto_state(alliance_id, state)
    return True


def alliance_distribution_payload(groups, include_special=True):
    payload = []
    order = ['sujetolog', 'luzhi'] if include_special else []
    order += sorted([g for g in groups if g.startswith('team')],
                    key=lambda g: int(g[4:]) if g[4:].isdigit() else 99)
    order += ['reserve']
    for key in order:
        players = groups.get(key) or []
        payload.append({
            'key': key,
            'title': RESERVOIR_GROUP_TITLES.get(key, key),
            'players': [p['nickname'] for p in players],
        })
    return payload


@app.route('/api/alliances')
def api_alliances():
    return jsonify({
        'success': True,
        'alliances': [
            {'abbr': a['abbr'], 'name': a['name']}
            for a in list_alliances()
            if (a['abbr'] or '').upper() != 'HEL'
        ],
    })


@app.route('/reservoir/alliances')
@login_required
def reservoir_alliances():
    # Отдельный раздел «Союзы» убран: всегда ведём в резервуар пользователя.
    return redirect(url_for('reservoir'))


@app.route('/reservoir/alliances/new', methods=['GET', 'POST'])
@login_required
def reservoir_alliance_new():
    if request.method == 'POST':
        abbr = (request.form.get('abbr') or '').strip().upper()
        name = (request.form.get('name') or '').strip()
        if not re.fullmatch(r'[A-Za-z]{3}', abbr):
            flash('Аббревиатура союза должна состоять ровно из 3 латинских букв.')
            return redirect(url_for('reservoir_alliance_new'))
        if abbr == 'HEL':
            flash('HEL — основной союз, создавать его не нужно. Он доступен в разделе «Резервуар».')
            return redirect(url_for('reservoir_alliance_new'))
        if len(name) < 2 or len(name) > 60:
            flash('Название союза — от 2 до 60 символов.')
            return redirect(url_for('reservoir_alliance_new'))
        if get_alliance_by_abbr(abbr):
            flash('Союз с такой аббревиатурой уже существует.')
            return redirect(url_for('reservoir_alliance_new'))
        alliance_id = create_alliance(abbr, name, session['user_id'])
        if not alliance_id:
            flash('Не удалось создать союз. Попробуйте ещё раз.')
            return redirect(url_for('reservoir_alliance_new'))
        if request.form.get('assign_admin'):
            set_alliance_admin(alliance_id, session['user_id'])
            flash('Союз создан! Вы назначены админом союза.')
        else:
            flash('Союз создан! Назначьте себя админом союза, чтобы редактировать карту.')
        return redirect(url_for('reservoir_alliance', abbr=abbr))
    return render_template('alliance_new.html')


def _load_alliance_or_404(abbr):
    alliance = get_alliance_by_abbr(abbr)
    if not alliance:
        flash('Союз не найден.')
        return None
    return alliance


@app.route('/reservoir/a/<abbr>')
@login_required
def reservoir_alliance(abbr):
    alliance = _load_alliance_or_404(abbr)
    if not alliance:
        return redirect(url_for('reservoir'))
    if not can_view_alliance(alliance):
        flash('Эта копия резервуара доступна только участникам союза ' + alliance['abbr'] + '.')
        return redirect(url_for('reservoir'))
    user = get_user_by_id(session['user_id'])
    game_date = reservoir_game_date(_now_msk())
    clear_old_alliance_signups(game_date)
    maybe_auto_distribute_alliance(alliance, game_date)
    signups = get_alliance_signups(alliance['id'], game_date)
    notes_now = get_alliance_map_data(alliance['id']).get('notes') or []
    groups, has_players = reservoir_auto_assignments(
        game_date, signups, include_special=False, team_count=alliance_team_count(notes_now))
    deadline = reservoir_signup_deadline(game_date)
    can_edit = can_edit_alliance(alliance)
    return render_template(
        'reservoir.html',
        res_scope='alliance',
        res_alliance=alliance,
        res_signup_url=url_for('reservoir_alliance_signup', abbr=alliance['abbr']),
        res_cancel_url=url_for('reservoir_alliance_cancel', abbr=alliance['abbr']),
        res_map_save_url=url_for('reservoir_alliance_map_save', abbr=alliance['abbr']),
        res_can_edit=can_edit,
        distribution=alliance_distribution_payload(groups, include_special=False),
        game_date=game_date,
        signups=signups,
        my_signup=has_alliance_signup(alliance['id'], game_date, session['user_id']),
        signup_open=reservoir_signups_open(),
        signup_deadline=deadline.strftime('%d.%m %H:%M') if deadline else '',
        is_linked=True,
        linked_nickname=((user[3] if user else '') or (user[1] if user else '')),
        is_admin=can_edit,
        auto_disabled=bool((get_alliance_auto_state(alliance['id']) or {}).get('disabled')),
        auto_last_run=(get_alliance_auto_state(alliance['id']) or {}).get('last_run') or '',
        map_json=json.dumps(get_alliance_map_data(alliance['id']), ensure_ascii=False),
    )


@app.route('/reservoir/a/<abbr>/signup', methods=['POST'])
@login_required
def reservoir_alliance_signup(abbr):
    alliance = _load_alliance_or_404(abbr)
    if not alliance:
        return redirect(url_for('reservoir'))
    if not can_view_alliance(alliance):
        flash('Подавать заявки могут только участники союза ' + alliance['abbr'] + '.')
        return redirect(url_for('reservoir'))
    game_date = reservoir_game_date(_now_msk())
    if not reservoir_signups_open():
        flash('Приём заявок на эту игру закрыт. Новые заявки — после обнуления в понедельник.')
        return redirect(url_for('reservoir_alliance', abbr=alliance['abbr']))
    answer = (request.form.get('answer') or '').strip().lower()
    if answer == 'many_no':
        many_tp, reserve = 'no', 0
    elif answer == 'reserve':
        many_tp, reserve = '', 1
    else:
        many_tp, reserve = 'yes', 0
    add_alliance_signup(alliance['id'], game_date, session['user_id'], many_tp, reserve)
    maybe_auto_distribute_alliance(alliance, game_date, force=True)
    flash('Заявка сохранена.')
    return redirect(url_for('reservoir_alliance', abbr=alliance['abbr']))


@app.route('/reservoir/a/<abbr>/cancel', methods=['POST'])
@login_required
def reservoir_alliance_cancel(abbr):
    alliance = _load_alliance_or_404(abbr)
    if not alliance:
        return redirect(url_for('reservoir'))
    if not can_view_alliance(alliance):
        flash('Отменять заявку могут только участники союза ' + alliance['abbr'] + '.')
        return redirect(url_for('reservoir'))
    game_date = reservoir_game_date(_now_msk())
    remove_alliance_signup(alliance['id'], game_date, session['user_id'])
    maybe_auto_distribute_alliance(alliance, game_date, force=True)
    flash('Заявка отменена.')
    return redirect(url_for('reservoir_alliance', abbr=alliance['abbr']))


@app.route('/reservoir/a/<abbr>/map/save', methods=['POST'])
@login_required
def reservoir_alliance_map_save(abbr):
    alliance = _load_alliance_or_404(abbr)
    if not alliance:
        return jsonify({'success': False, 'error': 'Союз не найден.'}), 404
    if not can_edit_alliance(alliance):
        return jsonify({'success': False, 'error': 'Редактировать карту может только админ союза.'}), 403
    clean, error = _clean_reservoir_map_payload(request.get_json(silent=True))
    if error:
        return jsonify({'success': False, 'error': error}), 400
    if not save_alliance_map_data(alliance['id'], clean):
        return jsonify({'success': False, 'error': 'Не удалось сохранить карту.'}), 500
    state = get_alliance_auto_state(alliance['id']) or {}
    state['week_key'] = reservoir_game_date(_now_msk())
    state['disabled'] = True
    save_alliance_auto_state(alliance['id'], state)
    return jsonify({'success': True})


@app.route('/reservoir/a/<abbr>/claim-admin', methods=['POST'])
@login_required
def reservoir_alliance_claim_admin(abbr):
    alliance = _load_alliance_or_404(abbr)
    if not alliance:
        return redirect(url_for('reservoir'))
    if alliance.get('admin_user_id') and alliance['admin_user_id'] != session['user_id']:
        flash('У этого союза уже есть админ.')
        return redirect(url_for('reservoir_alliance', abbr=alliance['abbr']))
    if set_alliance_admin(alliance['id'], session['user_id']):
        flash('Вы назначены админом союза.')
    else:
        flash('Не удалось назначить админа.')
    return redirect(url_for('reservoir_alliance', abbr=alliance['abbr']))


# ============================================================
# АДМИН-ПАНЕЛЬ
# ============================================================

def _admin_reset_redirect(default_target):
    """Возврат на страницу сбросов, если действие запущено оттуда."""
    if request.form.get('next') == 'resets':
        return redirect(url_for('admin_resets'))
    return redirect(default_target)


@app.route('/admin')
@admin_required
def admin_panel():
    stats = get_site_stats()
    stats['visits'] = get_counter_value('visits')
    stats['created_label'] = format_site_date(stats.get('created_at'))
    return render_template('admin.html', stats=stats,
                           is_super_admin=is_super_admin())


@app.route('/admin/resets')
@super_admin_required
def admin_resets():
    return render_template('admin_resets.html')


@app.route('/admin/rating-tooltip', methods=['GET', 'POST'])
@super_admin_required
def admin_rating_tooltip():
    if request.method == 'POST':
        text = request.form.get('tooltip_text', '').strip()
        if set_setting('rating_tooltip_text', text):
            increment_counter('admin_actions')
            flash('Текст тултипа сохранён!')
        else:
            flash('Ошибка при сохранении.')
        return redirect(url_for('admin_rating_tooltip'))

    current = get_setting('rating_tooltip_text', '')
    return render_template('admin_tooltip.html', tooltip_text=current)


@app.route('/admin/reset-apples', methods=['POST'])
@super_admin_required
def admin_reset_apples():
    if reset_apples():
        increment_counter('admin_actions')
        flash('Все яблоки сброшены!')
    else:
        flash('Ошибка при сбросе яблок.')
    return _admin_reset_redirect(url_for('admin_panel'))


@app.route('/admin/reset-my-apples', methods=['POST'])
@super_admin_required
def admin_reset_my_apples():
    user_id = session['user_id']
    if reset_apples_given_by_user(user_id):
        increment_counter('admin_actions')
        flash('Ваши отданные яблоки обнулены — можно снова подарить 5 штук!')
    else:
        flash('Ошибка при обнулении.')
    return _admin_reset_redirect(url_for('admin_panel'))


# ============================================================
# ЗОЛОТЫЕ БОЛТИКИ В АДМИНКЕ
# ============================================================

@app.route('/admin/bolts')
@admin_required
def admin_bolts():
    counts = get_gold_bolts_received_map()
    bonuses = get_gold_bolts_bonus_map()
    players = []
    for row in get_total_rating():
        nick = row[0]
        players.append({
            'nickname': nick,
            'bolts': counts.get(nick, 0),
            'bonus': bonuses.get(nick, 0),
        })
    players.sort(key=lambda p: p['nickname'].casefold())
    bolt_avg, bolt_value = get_gold_bolt_value()
    return render_template('admin_bolts.html',
                           players=players,
                           history=get_all_gold_bolts(),
                           bolt_avg=bolt_avg,
                           bolt_value=bolt_value,
                           is_super_admin=is_super_admin())


@app.route('/admin/bolts/give', methods=['POST'])
@admin_required
def admin_bolts_give():
    nickname = request.form.get('nickname', '').strip()
    ok, message, count, bonus, avg = give_gold_bolt(session['user_id'], nickname)
    if ok:
        increment_counter('admin_actions')

    wants_json = (request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                  or request.accept_mimetypes.best == 'application/json')
    if wants_json:
        if not ok:
            return jsonify({'success': False, 'error': message}), 400
        return jsonify({
            'success': True,
            'message': message,
            'nickname': nickname,
            'count': count,
            'bonus': bonus,
            'avg': avg,
            'giver': session.get('username', '—'),
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        })

    flash(message)
    return redirect(url_for('admin_bolts'))


@app.route('/admin/bolts/reset-all', methods=['POST'])
@super_admin_required
def admin_bolts_reset_all():
    if reset_gold_bolts():
        increment_counter('admin_actions')
        flash('Все золотые болтики сброшены. Бонусы убраны из общего рейтинга.')
    else:
        flash('Ошибка при сбросе болтиков.')
    return _admin_reset_redirect(url_for('admin_bolts'))


@app.route('/admin/bolts/reset-my', methods=['POST'])
@super_admin_required
def admin_bolts_reset_my():
    if reset_gold_bolts_given_by_user(session['user_id']):
        increment_counter('admin_actions')
        flash('Все болтики, которые вы дарили, сброшены.')
    else:
        flash('Ошибка при сбросе ваших болтиков.')
    return _admin_reset_redirect(url_for('admin_bolts'))


@app.route('/admin/bolts/reset-player/<nickname>', methods=['POST'])
@super_admin_required
def admin_bolts_reset_player(nickname):
    if reset_gold_bolts_for_player(nickname):
        increment_counter('admin_actions')
        flash(f'Болтики игрока {nickname} сброшены.')
    else:
        flash(f'Ошибка при сбросе болтиков игрока {nickname}.')
    return redirect(url_for('admin_bolts'))


@app.route('/admin/ratings-manual')
@admin_required
def admin_ratings_manual():
    rating_type = request.args.get('rating', 'duel')
    if rating_type not in ('duel', 'arcadia'):
        rating_type = 'duel'
    return render_template('admin_ratings_manual.html',
                           rating_type=rating_type,
                           display_name=get_rating_display_name(rating_type),
                           rating=get_latest_rating(rating_type))


@app.route('/admin/ratings-manual/add', methods=['POST'])
@admin_required
def admin_ratings_manual_add():
    rating_type = request.form.get('rating_type', 'duel')
    if rating_type not in ('duel', 'arcadia'):
        flash('Неверный тип рейтинга.')
        return redirect(url_for('admin_ratings_manual'))
    nickname = request.form.get('nickname', '').strip()
    points = request.form.get('points', '0')
    ok, message = add_player_to_rating(rating_type, nickname, points)
    if ok:
        increment_counter('admin_actions')
        if rating_type == 'duel':
            _avg, _bonus, updated = recalculate_gold_bolt_bonuses()
            if updated:
                message += f' Стоимость болтиков пересчитана: {_bonus} очков.'
        flash(message)
    else:
        flash(message)
    return redirect(url_for('admin_ratings_manual', rating=rating_type))


@app.route('/admin/ratings-manual/edit', methods=['POST'])
@admin_required
def admin_ratings_manual_edit():
    rating_type = request.form.get('rating_type', 'duel')
    if rating_type not in ('duel', 'arcadia'):
        flash('Неверный тип рейтинга.')
        return redirect(url_for('admin_ratings_manual'))
    nickname = request.form.get('nickname', '').strip()
    points = request.form.get('points', '')
    ok, message = update_player_points(rating_type, nickname, points)
    if ok:
        increment_counter('admin_actions')
        if rating_type == 'duel':
            _avg, _bonus, updated = recalculate_gold_bolt_bonuses()
            if updated:
                message += f' Стоимость болтиков пересчитана: {_bonus} очков.'
        flash(message)
    else:
        flash(message)
    return redirect(url_for('admin_ratings_manual', rating=rating_type))


@app.route('/admin/reset-state-tables', methods=['POST'])
@super_admin_required
def admin_reset_state_tables():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DROP TABLE IF EXISTS state_cells")
        cursor.execute("DROP TABLE IF EXISTS state_legend")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS state_legend (
                id SERIAL PRIMARY KEY,
                color TEXT NOT NULL,
                label TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS state_cells (
                id SERIAL PRIMARY KEY,
                cell_index INTEGER NOT NULL UNIQUE,
                color TEXT,
                label TEXT,
                updated_at TEXT NOT NULL
            )
        """)
        conn.commit()

        increment_counter('admin_actions')
        flash('Таблицы карты штата пересозданы. Данные очищены.')
    except Exception as e:
        print(f"reset_state_tables error: {e}")
        conn.rollback()
        flash(f'Ошибка: {e}')
    finally:
        conn.close()

    return _admin_reset_redirect(url_for('admin_panel'))


@app.route('/admin/squads')
@admin_required
def admin_squads():
    accounts = get_all_users_with_squads()
    return render_template('admin_squads.html', accounts=accounts)


@app.route('/admin/squads/<int:user_id>', methods=['POST'])
@admin_required
def admin_squads_save(user_id):
    if not get_user_by_id(user_id):
        flash('Игрок не найден.')
        return redirect(url_for('admin_squads'))

    parsed = []
    for i in range(1, 6):
        value = _parse_squad(request.form.get(f'squad_{i}', ''))
        if value == 'err':
            flash(f'Игрок ID {user_id}: неверный формат БМ. Пример: 103,5 или 103.5')
            return redirect(url_for('admin_squads'))
        parsed.append(value)

    if update_user_squads(user_id, parsed):
        increment_counter('admin_actions')
        flash('Боевая мощь игрока сохранена.')
    else:
        flash('Не удалось сохранить боевую мощь.')
    return redirect(url_for('admin_squads'))


@app.route('/admin/players')
@admin_required
def admin_players():
    accounts = get_all_users()
    linked = get_linked_nicknames()
    all_nicks = [row[0] for row in get_total_rating()]

    link_filter = (request.args.get('link') or 'all').strip()
    alliance_raw = (request.args.get('alliance') or '').strip()
    alliance_filter = 'all' if alliance_raw.lower() in ('', 'all') else alliance_raw.upper()
    login_filter = (request.args.get('login') or 'all').strip()
    sort_filter = (request.args.get('sort') or 'default').strip()

    now = datetime.now()
    alliances = sorted({(acc[5] or '').upper() for acc in accounts if (acc[5] or '').strip()})

    def parse_last_login(value):
        if not value:
            return None
        try:
            return datetime.strptime(value[:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return None

    def last_login_ok(value):
        if login_filter == 'all':
            return True
        moment = parse_last_login(value)
        if login_filter == 'never':
            return moment is None
        if moment is None:
            return False
        delta = now - moment
        if login_filter == 'today':
            return moment.date() == now.date()
        if login_filter == 'week':
            return delta.days < 7
        if login_filter == 'month':
            return delta.days < 30
        if login_filter == 'year':
            return delta.days < 365
        return True

    players_view = []
    for acc in accounts:
        alliance = (acc[5] or '').upper() if len(acc) > 5 else ''
        last_login = acc[6] if len(acc) > 6 else ''

        if link_filter == 'yes' and not acc[2]:
            continue
        if link_filter == 'no' and acc[2]:
            continue
        if alliance_filter != 'all' and alliance != alliance_filter:
            continue
        if not last_login_ok(last_login):
            continue

        rank_data = get_player_rank_data(acc[2]) if acc[2] else None
        players_view.append({
            'id': acc[0],
            'username': acc[1],
            'linked_nickname': acc[2],
            'role': acc[3],
            'created_at': acc[4],
            'alliance': alliance,
            'last_login': last_login,
            'rank_data': rank_data,
        })

    if sort_filter == 'login_desc':
        players_view.sort(key=lambda p: p['last_login'] or '', reverse=True)
    elif sort_filter == 'login_asc':
        players_view.sort(key=lambda p: p['last_login'] or '')

    return render_template('admin_players.html',
                           players=players_view,
                           linked=linked,
                           all_nicks=all_nicks,
                           alliances=alliances,
                           filters={
                               'link': link_filter,
                               'alliance': alliance_filter,
                               'login': login_filter,
                               'sort': sort_filter,
                           },
                           total_accounts=len(accounts),
                           is_super_admin=is_super_admin(),
                           current_user_id=session['user_id'])


@app.route('/admin/players/unlink/<int:user_id>', methods=['POST'])
@admin_required
def admin_players_unlink(user_id):
    if unlink_user_nickname(user_id):
        if user_id == session.get('user_id'):
            session['linked_nickname'] = ''
        increment_counter('admin_actions')
        flash('Связь с ником удалена.')
    else:
        flash('Ошибка при отвязке.')
    return redirect(url_for('admin_players'))


@app.route('/admin/players/link/<int:user_id>', methods=['POST'])
@admin_required
def admin_players_link(user_id):
    nickname = request.form.get('nickname', '').strip()
    if not nickname:
        flash('Выберите ник!')
        return redirect(url_for('admin_players'))
    linked = get_linked_nicknames()
    if nickname in linked:
        flash('Этот ник уже привязан к другому аккаунту.')
        return redirect(url_for('admin_players'))
    if link_user_nickname(user_id, nickname):
        if user_id == session.get('user_id'):
            session['linked_nickname'] = nickname
        increment_counter('admin_actions')
        flash(f'Привязано: {nickname}')
    else:
        flash('Ошибка при привязке.')
    return redirect(url_for('admin_players'))


@app.route('/admin/players/delete/<int:user_id>', methods=['POST'])
@admin_required
def admin_players_delete(user_id):
    target = get_user_by_id(user_id)
    if not target:
        flash('Пользователь не найден.')
        return redirect(url_for('admin_players'))
    if user_id == session['user_id']:
        flash('Нельзя удалить самого себя.')
        return redirect(url_for('admin_players'))
    if target[4] == 'super_admin':
        flash('Нельзя удалить супер-администратора.')
        return redirect(url_for('admin_players'))
    if target[4] == 'admin' and not is_super_admin():
        flash('Только супер-администратор может удалять администраторов.')
        return redirect(url_for('admin_players'))
    if target[4] in ('reservoir', 'state_admin') and not is_super_admin():
        flash('Только супер-администратор может удалять эту роль.')
        return redirect(url_for('admin_players'))
    if delete_user(user_id):
        increment_counter('admin_actions')
        flash('Аккаунт удалён.')
    else:
        flash('Ошибка при удалении.')
    return redirect(url_for('admin_players'))


@app.route('/admin/players/change-username/<int:user_id>', methods=['POST'])
@admin_required
def admin_players_change_username(user_id):
    target = get_user_by_id(user_id)
    if not target:
        flash('Пользователь не найден.')
        return redirect(url_for('admin_players'))
    if target[4] == 'super_admin' and not is_super_admin():
        flash('Только супер-администратор может менять супер-администратора.')
        return redirect(url_for('admin_players'))
    if target[4] in ('admin', 'reservoir', 'state_admin') and not is_super_admin() and user_id != session['user_id']:
        flash('Только супер-администратор может менять других администраторов.')
        return redirect(url_for('admin_players'))
    new_username = request.form.get('new_username', '').strip()
    if not new_username or len(new_username) < 2:
        flash('Новый логин слишком короткий!')
        return redirect(url_for('admin_players'))
    if update_user_username(user_id, new_username):
        increment_counter('admin_actions')
        if user_id == session['user_id']:
            session['username'] = new_username
        flash(f'Логин изменён на «{new_username}».')
    else:
        flash('Ошибка: возможно, такой логин уже занят.')
    return redirect(url_for('admin_players'))


@app.route('/admin/players/change-password/<int:user_id>', methods=['POST'])
@admin_required
def admin_players_change_password(user_id):
    target = get_user_by_id(user_id)
    if not target:
        flash('Пользователь не найден.')
        return redirect(url_for('admin_players'))
    if target[4] == 'super_admin' and not is_super_admin():
        flash('Только супер-администратор может менять пароль супер-администратора.')
        return redirect(url_for('admin_players'))
    if target[4] in ('admin', 'reservoir', 'state_admin') and not is_super_admin() and user_id != session['user_id']:
        flash('Только супер-администратор может менять пароли других администраторов.')
        return redirect(url_for('admin_players'))
    new_password = request.form.get('new_password', '').strip()
    if not new_password or len(new_password) < 4:
        flash('Пароль слишком короткий!')
        return redirect(url_for('admin_players'))
    if update_user_password(user_id, new_password):
        increment_counter('admin_actions')
        flash('Пароль изменён.')
    else:
        flash('Ошибка при смене пароля.')
    return redirect(url_for('admin_players'))


@app.route('/admin/players/change-role/<int:user_id>', methods=['POST'])
@super_admin_required
def admin_players_change_role(user_id):
    target = get_user_by_id(user_id)
    if not target:
        flash('Пользователь не найден.')
        return redirect(url_for('admin_players'))
    new_role = request.form.get('new_role', '').strip()
    if new_role not in ('player', 'reservoir', 'state_admin', 'admin'):
        flash('Неверная роль.')
        return redirect(url_for('admin_players'))
    if user_id == session['user_id']:
        flash('Нельзя менять роль самому себе.')
        return redirect(url_for('admin_players'))
    if update_user_role(user_id, new_role):
        increment_counter('admin_actions')
        flash(f'Роль пользователя «{target[1]}» изменена на «{new_role}».')
    else:
        flash('Ошибка при смене роли.')
    return redirect(url_for('admin_players'))


# ============================================================
# ЗАГРУЗКА РЕЙТИНГА
# ============================================================

@app.route('/upload/<rating_type>', methods=['POST'])
@admin_required
def upload_file(rating_type):
    rating_types = get_all_rating_types()
    rt_ids = [rt['id'] for rt in rating_types]
    if rating_type not in rt_ids or rating_type in ('total', 'events'):
        flash('Неверный тип рейтинга!')
        return redirect(url_for('index'))

    if 'file' not in request.files:
        flash('Файл не выбран')
        return redirect(url_for('rating_view', rating_type=rating_type))

    file = request.files['file']
    if file.filename == '':
        flash('Файл не выбран')
        return redirect(url_for('rating_view', rating_type=rating_type))

    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        try:
            hidden_rows = set()
            try:
                if filepath.lower().endswith('.xlsx'):
                    from openpyxl import load_workbook
                    wb = load_workbook(filepath, data_only=True, read_only=False)
                    ws = wb.active
                    # Скрытые строки Excel не должны попадать в рейтинг:
                    # пользователь их не видит, а pandas их читает.
                    hidden_rows = {
                        idx for idx, dim in ws.row_dimensions.items() if dim.hidden
                    }
                    wb.close()
            except Exception as e:
                print(f"hidden rows check skipped: {e}")

            df = pd.read_excel(filepath, header=None)
            df_clean = df[[0, 3]].dropna()

            rating_list = []
            skipped_hidden = 0
            for index, row in df_clean.iterrows():
                excel_row = index + 1
                if excel_row in hidden_rows:
                    skipped_hidden += 1
                    continue
                nickname = str(row[0]).strip()
                try:
                    points = float(row[3])
                    points = int(points) if points == int(points) else points
                except:
                    points = 0
                if nickname and points > 0:
                    rating_list.append((nickname, points))

            if not rating_list:
                flash('Не удалось найти данные в колонках A и D.')
                return redirect(url_for('rating_view', rating_type=rating_type))

            uploaded_names = {nickname for nickname, _ in rating_list}
            alias_pairs = get_alias_resolutions(uploaded_names)
            missing_targets = sorted({new for _, new in alias_pairs if new not in uploaded_names})

            if not save_rating(rating_type, rating_list):
                flash('Не удалось сохранить рейтинг. Изменения отменены.')
                return redirect(url_for('rating_view', rating_type=rating_type))

            if rating_type == 'duel':
                avg, bonus, updated = recalculate_gold_bolt_bonuses()
                if updated:
                    flash(f'Золотые болтики пересчитаны: {updated} шт. по {bonus} очков '
                          f'(50% от среднего по союзу {avg:.1f}).')

            all_players = get_all_players(rating_type)
            increment_counter('admin_actions')
            flash(f'Рейтинг обновлен! Добавлено {len(rating_list)} записей. Всего: {len(all_players)} игроков.')

            if skipped_hidden:
                flash(f'Пропущено скрытых строк Excel: {skipped_hidden}.')

            if alias_pairs:
                shown = ', '.join(f'{old} → {new}' for old, new in alias_pairs[:6])
                if len(alias_pairs) > 6:
                    shown += f' и ещё {len(alias_pairs) - 6}'
                flash(f'Применены связи ников: {shown}.')

            if missing_targets:
                shown = ', '.join(missing_targets[:6])
                if len(missing_targets) > 6:
                    shown += f' и ещё {len(missing_targets) - 6}'
                flash(
                    f'Внимание: в таблице нет ников «{shown}», но очки по связям ушли на них. '
                    'Если это ошибка, удалите лишнюю связь в «Управлении никнеймами» '
                    'или удалите эту строку из рейтинга — связь удалится вместе с ней.'
                )
        except Exception as e:
            flash(f'Ошибка: {e}')
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)

        return redirect(url_for('rating_view', rating_type=rating_type))
    else:
        flash('Разрешены только .xlsx или .xls')
        return redirect(url_for('rating_view', rating_type=rating_type))


# ============================================================
# УПРАВЛЕНИЕ НИКНЕЙМАМИ
# ============================================================

@app.route('/manage-nicknames', methods=['GET', 'POST'])
@admin_required
def manage_nicknames():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            current_nickname = request.form.get('current_nickname', '').strip()
            old_nickname = request.form.get('old_nickname', '').strip()
            if current_nickname and old_nickname:
                if add_nickname_alias(current_nickname, old_nickname):
                    increment_counter('admin_actions')
                    flash(f'Связь добавлена: "{old_nickname}" → "{current_nickname}"')
                else:
                    flash('Ошибка при добавлении связи')
            else:
                flash('Заполните оба поля!')
        elif action == 'delete':
            old_nickname = request.form.get('old_nickname')
            if old_nickname:
                delete_nickname_alias(old_nickname)
                increment_counter('admin_actions')
                flash(f'Связь для "{old_nickname}" удалена')
        return redirect(url_for('manage_nicknames'))

    aliases = get_nickname_aliases()
    players_duel = get_all_players('duel')
    players_arcadia = get_all_players('arcadia')
    players = sorted(set(players_duel + players_arcadia))

    return render_template('manage_nicknames.html',
                           aliases=aliases,
                           players=players,
                           rating_types=get_all_rating_types())


@app.route('/reset-rating/<rating_type>', methods=['POST'])
@admin_required
def reset_rating_route(rating_type):
    rating_types = get_all_rating_types()
    rt_ids = [rt['id'] for rt in rating_types]
    if rating_type not in rt_ids or rating_type == 'total':
        flash('Неверный тип рейтинга!')
        return redirect(url_for('index'))

    if rating_type == 'events':
        if reset_gold_bolts():
            increment_counter('admin_actions')
            flash('Рейтинг Ивентов сброшен: все болтики удалены.')
        else:
            flash('Ошибка при сбросе болтиков.')
        return _admin_reset_redirect(url_for('rating_view', rating_type='events'))

    if reset_rating(rating_type):
        increment_counter('admin_actions')
        if rating_type == 'duel':
            flash('Рейтинг Дуэли сброшен. Яблоки и игроки сохранены.')
        elif rating_type == 'arcadia':
            flash('Рейтинг Аркадии сброшен. Яблоки и игроки сохранены.')
        else:
            flash('Рейтинг сброшен.')
    else:
        flash('Ошибка при сбросе рейтинга')

    return _admin_reset_redirect(url_for('rating_view', rating_type=rating_type))


@app.route('/delete-player/<rating_type>/<nickname>', methods=['POST'])
@admin_required
def delete_player_route(rating_type, nickname):
    rating_types = get_all_rating_types()
    rt_ids = [rt['id'] for rt in rating_types]
    if rating_type not in rt_ids or rating_type == 'total':
        flash('Неверный тип рейтинга!')
        return redirect(url_for('index'))
    if rating_type == 'events':
        if reset_gold_bolts_for_player(nickname):
            increment_counter('admin_actions')
            flash(f'Болтики игрока "{nickname}" сброшены.')
        else:
            flash(f'Ошибка при сбросе болтиков игрока "{nickname}"')
        return redirect(url_for('rating_view', rating_type='events'))
    if delete_player(rating_type, nickname):
        increment_counter('admin_actions')
        flash(f'Игрок "{nickname}" удалён!')
    else:
        flash(f'Ошибка при удалении игрока "{nickname}"')
    return redirect(url_for('rating_view', rating_type=rating_type))


@app.route('/delete-total-player/<nickname>', methods=['POST'])
@admin_required
def delete_total_player_route(nickname):
    """Удаляет строку из общего рейтинга: результаты и история обеих дисциплин."""
    if delete_player_from_all_ratings(nickname):
        increment_counter('admin_actions')
        flash(f'Игрок "{nickname}" удалён из общего рейтинга (Дуэль, Аркадия и болтики).')
    else:
        flash(f'Ошибка при удалении игрока "{nickname}"')
    return redirect(url_for('rating_view', rating_type='total'))


# ============================================================
# СТАТИСТИКА
# ============================================================

@app.route('/rating-stats')
@admin_required
def rating_stats():
    count_once('visits', 'counted_visit')
    visit_count = get_counter_value('visits')
    home_count = get_counter_value('home')
    turtle_count = get_counter_value('turtle_calculator')
    hero_count = get_counter_value('hero_calculator')
    chart_count = get_counter_value('chart_views')
    admin_count = get_counter_value('admin_actions')

    return render_template('rating_stats.html',
                           visit_count=visit_count,
                           home_count=home_count,
                           turtle_count=turtle_count,
                           hero_count=hero_count,
                           chart_count=chart_count,
                           admin_count=admin_count,
                           rating_types=get_all_rating_types())


# ============================================================
# КАРТА ШТАТА
# ============================================================

@app.route('/state')
def state_view():
    count_once('visits', 'counted_visit')
    user = get_user_by_id(session['user_id']) if session.get('user_id') else None
    return render_template('state.html',
                           active_tab='instruction',
                           current_user=user,
                           current_username=session.get('username', ''),
                           my_maps=(get_state_maps_for_user(user[0]) if user else []),
                           is_admin=is_admin(),
                           is_logged_in=bool(user))


@app.route('/state/pearl')
def state_pearl():
    return redirect(url_for('state_draw', season='pearl'))


@app.route('/state/draw')
def state_draw():
    count_once('visits', 'counted_visit')
    user = get_user_by_id(session['user_id']) if session.get('user_id') else None
    return render_template('state.html',
                           active_tab='draw',
                           current_user=user,
                           current_username=session.get('username', ''),
                           my_maps=(get_state_maps_for_user(user[0]) if user else []),
                           is_admin=is_admin(),
                           is_logged_in=bool(user))


@app.route('/state/maps/<int:map_id>')
def state_map_get(map_id):
    item = get_state_map(map_id)
    if not item:
        return jsonify({'success': False, 'error': 'Карта не найдена.'}), 404
    if not session.get('user_id') or not can_view_state_map(
            map_id, session['user_id'], session.get('role', '')):
        return jsonify({'success': False, 'error': 'Нет доступа к этой карте.'}), 403
    item['can_edit'] = bool(session.get('user_id')) and can_edit_state_map(
        map_id, session['user_id'], session.get('role', ''))
    item['is_owner'] = item.get('owner_user_id') == session.get('user_id')
    item['can_manage_access'] = bool(
        (item['is_owner'] and session_user_linked()) or is_admin())
    return jsonify({'success': True, 'map': item})


@app.route('/state/maps')
def state_maps_list():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    return jsonify({'success': True, 'maps': get_state_maps_for_user(session['user_id'])})


@app.route('/state/maps/save', methods=['POST'])
def state_map_save():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите, чтобы сохранять карты.'}), 401
    data = request.get_json() or {}
    season = (data.get('season') or '').strip()
    version_name = (data.get('version_name') or '').strip()
    state_name = (data.get('state_name') or '').strip()
    union_name = (data.get('union_name') or '').strip()
    legend = data.get('legend') or []
    cells = data.get('cells') or []
    comment = (data.get('comment') or '').strip()
    if len(comment) > 2000:
        return jsonify({'success': False, 'error': 'Комментарий слишком длинный (до 2000 символов).'}), 400
    if season not in ('s1', 's2', 's3', 's4', 's5', 'pearl'):
        return jsonify({'success': False, 'error': 'Неверный сезон.'}), 400
    if not version_name or not state_name or not union_name:
        return jsonify({'success': False, 'error': 'Заполните название версии, штат и союз.'}), 400
    if not isinstance(legend, list) or not isinstance(cells, list):
        return jsonify({'success': False, 'error': 'Неверные данные карты.'}), 400

    map_id = data.get('map_id')
    if map_id:
        try:
            map_id = int(map_id)
        except (TypeError, ValueError):
            map_id = None
        if map_id and not can_edit_state_map(map_id, session['user_id'], session.get('role', '')):
            return jsonify({'success': False, 'error': 'Нет доступа к этой карте.'}), 403
        ok = update_state_map(map_id, season, version_name, state_name, union_name, legend, cells, comment)
        if not ok:
            return jsonify({'success': False, 'error': 'Не удалось обновить карту.'}), 500
        increment_counter('admin_actions')
        return jsonify({'success': True, 'map_id': map_id})

    new_id = create_state_map(season, version_name, state_name, union_name,
                              session['user_id'], legend, cells, comment)
    if not new_id:
        return jsonify({'success': False, 'error': 'Не удалось сохранить карту.'}), 500
    increment_counter('admin_actions')
    return jsonify({'success': True, 'map_id': new_id})


@app.route('/state/maps/<int:map_id>/legend', methods=['POST'])
def state_map_legend_save(map_id):
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите, чтобы сохранять легенду.'}), 401
    if not can_edit_state_map(map_id, session['user_id'], session.get('role', '')):
        return jsonify({'success': False, 'error': 'Нет доступа к этой карте.'}), 403
    data = request.get_json() or {}
    legend = data.get('legend') or []
    if not isinstance(legend, list):
        return jsonify({'success': False, 'error': 'Неверная легенда.'}), 400
    if not update_state_map_legend(map_id, legend):
        return jsonify({'success': False, 'error': 'Не удалось сохранить легенду.'}), 500
    return jsonify({'success': True})


def _access_lists_payload():
    lists = get_state_access_lists(session['user_id'])
    if is_admin():
        members = get_linked_players()
        lists.insert(0, {
            'id': 'system-linked',
            'name': 'Все игроки с никнеймом',
            'system': True,
            'members': members,
            'updated_at': '',
        })
    return lists


@app.route('/state/maps/<int:map_id>/access', methods=['GET', 'POST'])
def state_map_access_route(map_id):
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    item = get_state_map(map_id)
    if not item:
        return jsonify({'success': False, 'error': 'Карта не найдена.'}), 404
    is_owner = item['owner_user_id'] == session['user_id']
    if not (is_owner or is_admin()):
        return jsonify({'success': False, 'error': 'Нет доступа.'}), 403
    if not session_user_linked():
        return jsonify({'success': False, 'error': 'Привяжите ник, чтобы управлять доступами к картам.'}), 403
    if request.method == 'GET':
        return jsonify({
            'success': True,
            'users': [{'id': u[0], 'username': u[1], 'selected': u[2], 'can_edit': u[3]}
                      for u in get_state_access_users(map_id)],
            'lists': _access_lists_payload(),
        })
    data = request.get_json() or {}
    access = data.get('access')
    if not isinstance(access, list):
        access = [{'user_id': uid, 'can_edit': False}
                  for uid in (data.get('user_ids') or [])]
    if not set_state_map_access(map_id, access):
        return jsonify({'success': False, 'error': 'Не удалось сохранить доступ.'}), 500
    return jsonify({'success': True})


@app.route('/state/access-lists', methods=['GET'])
def state_access_lists_route():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    if not session_user_linked():
        return jsonify({'success': False, 'error': 'Привяжите ник, чтобы работать со списками доступа.'}), 403
    return jsonify({'success': True, 'lists': _access_lists_payload()})


@app.route('/state/access-lists', methods=['POST'])
def state_access_list_create():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    if not session_user_linked():
        return jsonify({'success': False, 'error': 'Привяжите ник, чтобы работать со списками доступа.'}), 403
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    if not name or len(name) > 60:
        return jsonify({'success': False, 'error': 'Укажите название списка (до 60 символов).'}), 400
    access = data.get('access')
    if not isinstance(access, list) or not access:
        return jsonify({'success': False, 'error': 'В списке нет отмеченных пользователей.'}), 400
    list_id = create_state_access_list(session['user_id'], name, access)
    if not list_id:
        return jsonify({'success': False, 'error': 'Не удалось сохранить список.'}), 500
    return jsonify({'success': True, 'list_id': list_id, 'lists': _access_lists_payload()})


@app.route('/state/access-lists/<int:list_id>', methods=['DELETE'])
def state_access_list_delete(list_id):
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    if not session_user_linked():
        return jsonify({'success': False, 'error': 'Привяжите ник, чтобы работать со списками доступа.'}), 403
    if not delete_state_access_list(session['user_id'], list_id):
        return jsonify({'success': False, 'error': 'Список не найден.'}), 404
    return jsonify({'success': True, 'lists': _access_lists_payload()})


@app.route('/state/maps/<int:map_id>/delete', methods=['POST'])
def state_map_delete(map_id):
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'Войдите в аккаунт.'}), 401
    item = get_state_map(map_id)
    if not item:
        return jsonify({'success': False, 'error': 'Карта не найдена.'}), 404
    if not (item['owner_user_id'] == session['user_id'] or is_admin()):
        return jsonify({'success': False, 'error': 'Нет доступа.'}), 403
    if not delete_state_map(map_id):
        return jsonify({'success': False, 'error': 'Не удалось удалить карту.'}), 500
    increment_counter('admin_actions')
    return jsonify({'success': True})


@app.route('/admin/state-maps')
@admin_required
def admin_state_maps():
    maps = get_all_state_maps()
    return render_template('admin_state_maps.html', maps=maps)


@app.route('/state/admin')
@admin_required
def state_admin_maps():
    return redirect(url_for('admin_state_maps'))


@app.route('/admin/state-maps/delete/<int:map_id>', methods=['POST'])
@admin_required
def admin_state_delete_map(map_id):
    if delete_state_map(map_id):
        flash('Карта удалена.')
    else:
        flash('Не удалось удалить карту.')
    return redirect(url_for('admin_state_maps'))


@app.route('/admin/state-maps/delete-all', methods=['POST'])
@admin_required
def admin_state_delete_all_maps():
    if delete_all_state_maps():
        flash('Все сохранённые карты удалены.')
    else:
        flash('Не удалось удалить карты.')
    return redirect(url_for('admin_state_maps'))


@app.route('/state/export')
@state_editor_required
def state_export():
    """Резервная копия карты штата (легенда + ячейки) без изменения данных."""
    backup = {
        'exported_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'legend': _state_legend_to_json(),
        'cells': [
            {'index': row[0], 'color': row[1], 'label': row[2]}
            for row in get_state_cells()
        ],
    }
    return Response(
        json.dumps(backup, ensure_ascii=False, indent=2),
        mimetype='application/json',
        headers={
            'Content-Disposition': 'attachment; filename=state-map-backup.json'
        },
    )


@app.route('/state/legend/add', methods=['POST'])
@state_editor_required
def state_legend_add():
    data = request.get_json() or {}
    color = (data.get('color') or '').strip()
    label = (data.get('label') or '').strip()
    if not color or not label:
        return jsonify({'success': False, 'error': 'Цвет и название обязательны'}), 400
    new_id = add_state_legend(color, label)
    if new_id:
        increment_counter('admin_actions')
        return jsonify({'success': True, 'legend': _state_legend_to_json()})
    return jsonify({'success': False, 'error': 'Ошибка добавления'}), 500


@app.route('/state/legend/delete/<int:legend_id>', methods=['POST'])
@state_editor_required
def state_legend_delete(legend_id):
    if delete_state_legend(legend_id):
        increment_counter('admin_actions')
        return jsonify({'success': True, 'legend': _state_legend_to_json()})
    return jsonify({'success': False, 'error': 'Ошибка удаления'}), 500


@app.route('/state/save', methods=['POST'])
@state_editor_required
def state_save():
    data = request.get_json() or {}
    cells = data.get('cells') or []
    if save_state_cells(cells):
        increment_counter('admin_actions')
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Ошибка сохранения'}), 500


# ============================================================
# КАЛЬКУЛЯТОР
# ============================================================

@app.route('/calculator')
def calculator():
    count_once('calculator', 'used_calculator')
    return render_template('calculator.html')


# ============================================================
# ЖУРНАЛ ОТПУСКОВ
# ============================================================

@app.route('/admin/merges')
@admin_required
def admin_merges():
    return render_template('admin_merges.html', records=get_all_merge_records())


@app.route('/admin/media', methods=['GET', 'POST'])
@admin_required
def admin_media():
    if request.method == 'POST':
        action = request.form.get('action', 'upload')
        if action == 'rename':
            asset_id = request.form.get('asset_id', type=int)
            title = request.form.get('title', '').strip()
            if not asset_id:
                flash('Файл не указан.')
            elif not title:
                flash('Название не может быть пустым.')
            elif len(title) > 120:
                flash('Название слишком длинное (максимум 120 символов).')
            elif update_media_asset_title(asset_id, title):
                increment_counter('admin_actions')
                flash('Название сохранено.')
            else:
                flash('Не удалось сохранить название.')
            return redirect(url_for('admin_media'))

        if action == 'delete':
            asset_id = request.form.get('asset_id', type=int)
            if not asset_id:
                flash('Файл не указан.')
            elif count_media_asset_usage(asset_id):
                flash('Этот файл используется в слайде карусели. Сначала замените его в слайде.')
            elif delete_media_asset(asset_id):
                increment_counter('admin_actions')
                flash('Файл удалён из альбома.')
            else:
                flash('Ошибка при удалении файла.')
            return redirect(url_for('admin_media'))

        files = request.files.getlist('files')
        if not files or all(not f.filename for f in files):
            flash('Выберите файлы для загрузки.')
            return redirect(url_for('admin_media'))

        saved = 0
        errors = []
        for file in files:
            if not file or not file.filename:
                continue
            _url, error = save_uploaded_media(file, session.get('username', ''))
            if error:
                errors.append(f'{file.filename}: {error}')
            else:
                saved += 1
        if saved:
            increment_counter('admin_actions')
            flash(f'Загружено в альбом: {saved}.')
        for error in errors[:5]:
            flash(error)
        return redirect(url_for('admin_media'))

    return render_template('admin_media.html', assets=get_media_assets())


@app.route('/admin/vacations', methods=['GET', 'POST'])
@admin_required
def admin_vacations():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'add':
            player_name = request.form.get('player_name', '').strip()
            comment = request.form.get('comment', '').strip()
            start_date = request.form.get('start_date', '').strip()
            end_date = request.form.get('end_date', '').strip()
            if player_name and start_date and end_date:
                if add_vacation_record(player_name, comment, start_date, end_date, session['username']):
                    increment_counter('admin_actions')
                    flash(f'Запись для "{player_name}" добавлена!')
                else:
                    flash('Ошибка при добавлении записи')
            else:
                flash('Заполните обязательные поля!')
        elif action == 'delete':
            record_id = request.form.get('record_id')
            if record_id:
                if delete_vacation_record(int(record_id)):
                    increment_counter('admin_actions')
                    flash('Запись удалена!')
                else:
                    flash('Ошибка при удалении записи')
        return redirect(url_for('admin_vacations'))

    records = get_all_vacation_records()
    return render_template('admin_vacations.html', records=records)


# ============================================================
# КАРУСЕЛЬ
# ============================================================

@app.route('/api/carousel/<int:slide_id>/view', methods=['POST'])
def carousel_slide_view(slide_id):
    views = increment_slide_views(slide_id)
    if views is None:
        return jsonify({'success': False}), 404
    return jsonify({'success': True, 'views': views})


@app.route('/apply', methods=['GET', 'POST'])
def apply():
    if request.method == 'POST':
        state = request.form.get('state', '').strip()
        union_name = request.form.get('union_name', '').strip()
        nickname = request.form.get('nickname', '').strip()
        coordinates = request.form.get('coordinates', '').strip()
        message = request.form.get('message', '').strip()
        if not all([state, union_name, nickname, coordinates, message]):
            flash('Заполните все обязательные поля заявки.')
        else:
            user_id = session.get('user_id')
            app_id = create_application(state, union_name, nickname, coordinates, message, user_id)
            if app_id:
                flash(f'Заявка отправлена {datetime.now().strftime("%d.%m.%Y %H:%M")}.')
                return redirect(url_for('apply', sent=1))
            flash('Не удалось отправить заявку. Попробуйте ещё раз.')
    return render_template(
        'apply.html',
        sent=request.args.get('sent') == '1',
        prefill_nickname=session.get('linked_nickname') or '',
    )


@app.route('/admin/apples-rating')
@admin_required
def admin_apples_rating():
    rows = get_apples_ranking()
    total_apples = sum(row[1] for row in rows)
    return render_template(
        'admin_apples_rating.html',
        rows=rows,
        total_apples=total_apples,
    )


@app.route('/admin/applications')
@admin_required
def admin_applications():
    applications = get_applications()
    mark_all_applications_read()
    return render_template('admin_applications.html', applications=applications)


@app.route('/admin/applications/<int:app_id>/delete', methods=['POST'])
@admin_required
def admin_application_delete(app_id):
    if delete_application(app_id):
        flash('Заявка удалена.')
    else:
        flash('Не удалось удалить заявку.')
    return redirect(url_for('admin_applications'))



@app.route('/admin/carousel', methods=['GET', 'POST'])
@admin_required
def admin_carousel():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'create':
            title = request.form.get('title', '').strip()
            content = request.form.get('content', '').strip()
            media_type = request.form.get('media_type', 'image')
            media_url = request.form.get('media_url', '').strip()
            poster_url = None
            position = int(request.form.get('position', 0) or 0)

            if 'media_file' in request.files:
                file = request.files['media_file']
                if file and file.filename:
                    uploaded_url, upload_error = save_uploaded_media(file, session.get('username', ''))
                    if uploaded_url:
                        media_url = uploaded_url
                    else:
                        flash(upload_error or 'Не удалось загрузить файл.')

            poster_data = request.form.get('poster_data', '').strip()
            if poster_data:
                poster_url = save_base64_media(poster_data, prefix='poster')

            if content:
                if create_slide(title, content, media_type, media_url, position, poster_url):
                    increment_counter('admin_actions')
                    flash('Слайд добавлен!')
                else:
                    flash('Ошибка при добавлении слайда')
            else:
                flash('Заполните текст слайда!')
        elif action == 'update':
            slide_id = request.form.get('slide_id')
            title = request.form.get('title', '').strip()
            content = request.form.get('content', '').strip()
            media_type = request.form.get('media_type', 'image')
            media_url = request.form.get('media_url', '').strip()
            position = int(request.form.get('position', 0) or 0)
            is_active = request.form.get('is_active') == 'on'

            existing = get_slide_by_id(int(slide_id)) if slide_id else None
            poster_url = existing[9] if existing and len(existing) > 9 else None

            if 'media_file' in request.files:
                file = request.files['media_file']
                if file and file.filename:
                    uploaded_url, upload_error = save_uploaded_media(file, session.get('username', ''))
                    if uploaded_url:
                        media_url = uploaded_url
                    else:
                        flash(upload_error or 'Не удалось загрузить файл.')

            poster_data = request.form.get('poster_data', '').strip()
            if poster_data:
                new_poster = save_base64_media(poster_data, prefix='poster')
                if new_poster:
                    poster_url = new_poster

            if request.form.get('remove_poster') == '1':
                poster_url = None

            if slide_id and content:
                if update_slide(int(slide_id), title, content, media_type, media_url, position, is_active, poster_url):
                    increment_counter('admin_actions')
                    flash('Слайд обновлен!')
                else:
                    flash('Ошибка при обновлении')
            else:
                flash('Заполните текст слайда!')
        elif action == 'position':
            slide_id = request.form.get('slide_id', type=int)
            position = request.form.get('position', type=int)
            if slide_id and position is not None and update_slide_position(slide_id, max(0, position)):
                increment_counter('admin_actions')
                if request.headers.get('X-Carousel-Ajax') == '1':
                    return jsonify({'success': True, 'slide_id': slide_id, 'position': max(0, position)})
                flash('Позиция слайда обновлена.')
            else:
                if request.headers.get('X-Carousel-Ajax') == '1':
                    return jsonify({'success': False, 'error': 'Не удалось изменить позицию.'}), 400
                flash('Не удалось изменить позицию.')
        elif action == 'reorder':
            raw = (request.form.get('order') or '').strip()
            try:
                ids = [int(x) for x in raw.split(',') if x.strip()]
            except (TypeError, ValueError):
                ids = []
            if ids and reorder_slides(ids):
                increment_counter('admin_actions')
                if request.headers.get('X-Carousel-Ajax') == '1':
                    return jsonify({'success': True, 'order': ids})
                flash('Порядок слайдов сохранён.')
            else:
                if request.headers.get('X-Carousel-Ajax') == '1':
                    return jsonify({'success': False, 'error': 'Не удалось сохранить порядок.'}), 400
                flash('Не удалось сохранить порядок слайдов.')
        elif action == 'set_apply_slide':
            slide_id = request.form.get('slide_id', type=int)
            if slide_id and get_slide_by_id(slide_id) and set_apply_slide(slide_id):
                increment_counter('admin_actions')
                flash('Слайд назначен окном подачи заявок.')
            else:
                flash('Не удалось назначить слайд для заявок.')
        elif action == 'delete':
            slide_id = request.form.get('slide_id')
            if slide_id:
                if delete_slide(int(slide_id)):
                    increment_counter('admin_actions')
                    flash('Слайд удален!')
                else:
                    flash('Ошибка при удалении')
        return redirect(url_for('admin_carousel'))

    slides = get_all_slides()
    return render_template('admin_carousel.html', slides=slides, media_assets=get_media_assets())


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=8000)
else:
    application = app
