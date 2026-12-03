from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .db import connect, initialize, now
from .recognition import MAX_IMAGE_BYTES, ModelUnavailableError, Recognizer, decode_image, match_features
from .schemas import AdoptionInput, AdoptionReview, CareInput, CatInput, CatPatch, PostInput, SightingInput

ROOT = Path(__file__).resolve().parents[1]


def cat_dict(row):
    result = dict(row)
    for key in ['neutered', 'vaccinated']:
        result[key] = bool(result[key])
    return result


def require_cat(conn, cat_id):
    row = conn.execute('SELECT * FROM cats WHERE id=?', (cat_id,)).fetchone()
    if row is None:
        raise HTTPException(404, '没有找到该猫咪档案')
    return cat_dict(row)


def create_app(data_dir=None, model_mode=None, seed=None):
    folder = Path(data_dir or os.getenv('MAOYU_DATA_DIR', str(ROOT / 'data'))).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    uploads = folder / 'uploads'
    uploads.mkdir(exist_ok=True)
    db_path = folder / 'maoyu.sqlite3'
    initialize(db_path, seed=seed if seed is not None else os.getenv('MAOYU_SEED_DEMO', '1') == '1')
    recognizer = Recognizer(model_mode or os.getenv('MAOYU_MODEL_MODE', 'lightweight'), os.getenv('MAOYU_MODEL_DIR', str(ROOT / 'models')))
    app = FastAPI(title='猫遇 · 智慧流浪猫治理', version='1.0.0')
    app.state.db_path = db_path
    app.state.recognizer = recognizer

    @app.middleware('http')
    async def local_origin_guard(request: Request, call_next):
        # Prevent another web page from silently writing to the local prototype.
        origin = request.headers.get('origin')
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and origin:
            try:
                source = urlsplit(origin)
                target = urlsplit(str(request.base_url))
                normalized = lambda u: (u.scheme, u.hostname, u.port or (443 if u.scheme == 'https' else 80))
                same_origin = (source.scheme in ('http', 'https') and not source.username
                               and not source.password and not source.path and not source.query
                               and not source.fragment and normalized(source) == normalized(target))
            except ValueError:
                same_origin = False
            if not same_origin:
                return JSONResponse({'detail': '只接受同源操作'}, status_code=403)
        return await call_next(request)

    @app.exception_handler(ModelUnavailableError)
    async def model_error(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=503)

    @app.get('/api/health')
    def health():
        status = recognizer.status()
        return {'status': 'ok', 'model_mode': status['mode'],
                'model_ready': status['ready'],
                'model_message': status['description'], 'feature_version': status['feature_version']}

    @app.get('/api/cats')
    def cats(q: str = Query('', max_length=100), community: str = Query('', max_length=80)):
        with connect(db_path) as conn:
            return [cat_dict(r) for r in conn.execute(
                "SELECT * FROM cats WHERE (name LIKE ? OR color LIKE ? OR description LIKE ?) AND (?='' OR community=?) ORDER BY id DESC",
                (f'%{q}%', f'%{q}%', f'%{q}%', community, community))]

    @app.post('/api/cats', status_code=201)
    def add_cat(payload: CatInput):
        values = payload.model_dump()
        with connect(db_path) as conn:
            cursor = conn.execute(f"INSERT INTO cats ({','.join(values)},created_at) VALUES ({','.join('?' for _ in values)},?)", (*values.values(), now()))
            return require_cat(conn, cursor.lastrowid)

    @app.get('/api/cats/{cat_id}')
    def cat(cat_id: int):
        with connect(db_path) as conn:
            result = require_cat(conn, cat_id)
            result['sightings'] = [dict(r) for r in conn.execute('SELECT * FROM sightings WHERE cat_id=? ORDER BY observed_at', (cat_id,))]
            result['care'] = [dict(r) for r in conn.execute('SELECT * FROM care WHERE cat_id=? ORDER BY id DESC', (cat_id,))]
            result['photos'] = [dict(r) for r in conn.execute('SELECT id,image_url,feature_version FROM photos WHERE cat_id=?', (cat_id,))]
            return result

    @app.patch('/api/cats/{cat_id}')
    def update_cat(cat_id: int, payload: CatPatch):
        values = payload.model_dump(exclude_unset=True)
        if any(v is None for v in values.values()):
            raise HTTPException(422, '档案字段不能设置为 null')
        with connect(db_path) as conn:
            require_cat(conn, cat_id)
            if values:
                conn.execute(f"UPDATE cats SET {','.join(k+'=?' for k in values)} WHERE id=?", (*values.values(), cat_id))
            return require_cat(conn, cat_id)

    async def read_image(file):
        try:
            return decode_image(await file.read(MAX_IMAGE_BYTES + 1))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await file.close()

    def save_image(image):
        filename = uuid.uuid4().hex + '.jpg'
        image.save(uploads / filename, 'JPEG', quality=90)
        return '/uploads/' + filename

    @app.post('/api/cats/{cat_id}/photos', status_code=201)
    async def register_photo(cat_id: int, file: UploadFile = File(...)):
        with connect(db_path) as conn:
            require_cat(conn, cat_id)
        image = await read_image(file)
        # CPU inference is serialized by the recognizer; thread pool keeps HTTP responsive.
        from starlette.concurrency import run_in_threadpool
        detections = await run_in_threadpool(recognizer.extract, image)
        if len(detections) != 1:
            raise HTTPException(422, '建库照片必须检测到恰好一只猫，请裁剪或更换照片')
        detection = detections[0]
        url = save_image(image)
        with connect(db_path) as conn:
            conn.execute('INSERT INTO photos(cat_id,image_url,features,feature_version) VALUES(?,?,?,?)',
                         (cat_id, url, json.dumps(detection['features']), detection['feature_version']))
            conn.execute('UPDATE cats SET photo_url=? WHERE id=?', (url, cat_id))
        return {'cat_id': cat_id, 'image_url': url, 'feature_version': detection['feature_version'], 'bbox': detection['bbox']}

    @app.post('/api/recognize')
    async def recognize(file: UploadFile = File(...)):
        image = await read_image(file)
        from starlette.concurrency import run_in_threadpool
        detections = await run_in_threadpool(recognizer.extract, image)
        with connect(db_path) as conn:
            rows = conn.execute('SELECT photos.cat_id,photos.features,cats.name FROM photos JOIN cats ON cats.id=photos.cat_id WHERE feature_version=?', (recognizer.feature_version,)).fetchall()
        references = [{'cat_id': r['cat_id'], 'features': json.loads(r['features'])} for r in rows]
        names = {r['cat_id']: r['name'] for r in rows}
        results = []
        for detection in detections:
            match = match_features(detection['features'], references)
            results.append({'bbox': detection['bbox'], 'detector': detection['detector'],
                            'confidence': detection['confidence'],
                            'candidates': [{**c, 'name': names[c['cat_id']]} for c in match['candidates']],
                            'suggested_cat_id': match['matched_cat_id'], 'reason': match['reason'],
                            'decision': 'matched' if match['reason'] == 'matched' else ('uncertain' if match['reason'] == 'ambiguous' else 'unknown')})
        return {'mode': recognizer.model_mode, 'message': recognizer.status()['description'], 'results': results,
                'image_url': save_image(image), 'width': image.width, 'height': image.height}

    @app.get('/api/sightings')
    def sightings(cat_id: int | None = None):
        with connect(db_path) as conn:
            return [dict(r) for r in conn.execute('SELECT sightings.*,cats.name,cats.community FROM sightings JOIN cats ON cats.id=sightings.cat_id WHERE (? IS NULL OR cat_id=?) ORDER BY observed_at', (cat_id, cat_id))]

    @app.post('/api/sightings', status_code=201)
    def add_sighting(payload: SightingInput):
        if payload.image_url and (not re.fullmatch(r'/uploads/[a-f0-9]{32}\.jpg', payload.image_url) or not (uploads / Path(payload.image_url).name).is_file()):
            raise HTTPException(422, '只能引用本系统已上传的照片')
        values = payload.model_dump()
        values['observed_at'] = payload.observed_at.isoformat()
        with connect(db_path) as conn:
            require_cat(conn, payload.cat_id)
            cursor = conn.execute(f"INSERT INTO sightings ({','.join(values)}) VALUES ({','.join('?' for _ in values)})", tuple(values.values()))
            return dict(conn.execute('SELECT * FROM sightings WHERE id=?', (cursor.lastrowid,)).fetchone())

    @app.post('/api/cats/{cat_id}/care', status_code=201)
    def add_care(cat_id: int, payload: CareInput):
        with connect(db_path) as conn:
            conn.execute('BEGIN IMMEDIATE')
            current = require_cat(conn, cat_id)
            if payload.kind == 'tnr' and current['health'] == 'urgent':
                raise HTTPException(409, '紧急救助中的猫咪应先完成专业评估，再安排绝育')
            cursor = conn.execute('INSERT INTO care(cat_id,kind,notes,created_at) VALUES(?,?,?,?)', (cat_id, payload.kind, payload.notes, now()))
            field, value = {'tnr': ('neutered', 1), 'vaccine': ('vaccinated', 1), 'rescue': ('health', 'observe')}[payload.kind]
            conn.execute(f'UPDATE cats SET {field}=? WHERE id=?', (value, cat_id))
            return {'id': cursor.lastrowid, 'cat': require_cat(conn, cat_id)}

    @app.get('/api/posts')
    def posts():
        with connect(db_path) as conn:
            return [dict(r) for r in conn.execute('SELECT posts.*,cats.name AS cat_name FROM posts LEFT JOIN cats ON cats.id=posts.cat_id ORDER BY posts.id DESC')]

    @app.post('/api/posts', status_code=201)
    def add_post(payload: PostInput):
        values = payload.model_dump()
        with connect(db_path) as conn:
            if payload.cat_id:
                require_cat(conn, payload.cat_id)
            cursor = conn.execute(f"INSERT INTO posts ({','.join(values)},created_at) VALUES ({','.join('?' for _ in values)},?)", (*values.values(), now()))
            if payload.category == 'rescue' and payload.cat_id:
                conn.execute("UPDATE cats SET health='urgent' WHERE id=?", (payload.cat_id,))
            return dict(conn.execute('SELECT * FROM posts WHERE id=?', (cursor.lastrowid,)).fetchone())

    @app.get('/api/adoptions')
    def adoptions():
        with connect(db_path) as conn:
            return [dict(r) for r in conn.execute('SELECT adoptions.*,cats.name AS cat_name FROM adoptions JOIN cats ON cats.id=adoptions.cat_id ORDER BY adoptions.id DESC')]

    @app.post('/api/adoptions', status_code=201)
    def apply_adoption(payload: AdoptionInput):
        values = payload.model_dump()
        with connect(db_path) as conn:
            conn.execute('BEGIN IMMEDIATE')
            if require_cat(conn, payload.cat_id)['adoption_status'] != 'available':
                raise HTTPException(409, '该猫咪当前不接受领养申请')
            cursor = conn.execute(f"INSERT INTO adoptions ({','.join(values)},status,created_at) VALUES ({','.join('?' for _ in values)},'pending',?)", (*values.values(), now()))
            return dict(conn.execute('SELECT * FROM adoptions WHERE id=?', (cursor.lastrowid,)).fetchone())

    @app.patch('/api/adoptions/{application_id}')
    def review_adoption(application_id: int, payload: AdoptionReview):
        with connect(db_path) as conn:
            conn.execute('BEGIN IMMEDIATE')
            application = conn.execute('SELECT * FROM adoptions WHERE id=?', (application_id,)).fetchone()
            if application is None:
                raise HTTPException(404, '申请不存在')
            if application['status'] != 'pending':
                raise HTTPException(409, '该申请已审核')
            cat = require_cat(conn, application['cat_id'])
            if payload.status == 'approved':
                if cat['adoption_status'] != 'available':
                    raise HTTPException(409, '该猫咪当前不可领养')
                conn.execute("UPDATE cats SET adoption_status='adopted' WHERE id=?", (cat['id'],))
                conn.execute("UPDATE adoptions SET status='rejected' WHERE cat_id=? AND status='pending' AND id<>?", (cat['id'], application_id))
            conn.execute('UPDATE adoptions SET status=? WHERE id=?', (payload.status, application_id))
            return dict(conn.execute('SELECT * FROM adoptions WHERE id=?', (application_id,)).fetchone())

    @app.get('/api/dashboard')
    def dashboard():
        with connect(db_path) as conn:
            cats_list = [cat_dict(r) for r in conn.execute('SELECT * FROM cats')]
            counts = {table: conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in ['cats', 'sightings', 'posts']}
            counts.update(neutered=sum(c['neutered'] for c in cats_list),
                          open_rescues=sum(c['health'] == 'urgent' for c in cats_list),
                          adoptions=conn.execute("SELECT COUNT(*) FROM adoptions WHERE status='pending'").fetchone()[0])
            priority, alerts = [], []
            for c in cats_list:
                if c['health'] == 'urgent':
                    alerts.append({'cat_id': c['id'], 'name': c['name'], 'type': 'rescue', 'message': '待救助：优先联系专业人员评估'})
                last = conn.execute('SELECT MAX(observed_at) FROM sightings WHERE cat_id=?', (c['id'],)).fetchone()[0]
                if last and (datetime.now(timezone.utc) - datetime.fromisoformat(last)).days >= 7 and c['adoption_status'] != 'adopted':
                    alerts.append({'cat_id': c['id'], 'name': c['name'], 'type': 'missing', 'message': '超过 7 天没有目击记录，请核查'})
                if c['neutered'] or c['adoption_status'] == 'adopted':
                    continue
                score, reasons = 50, ['尚未绝育 +50']
                if c['sex'] == 'female':
                    score += 20
                    reasons.append('雌性繁殖管理 +20')
                frequency = conn.execute('SELECT COUNT(*) FROM sightings WHERE cat_id=?', (c['id'],)).fetchone()[0]
                score += min(frequency * 2, 20)
                reasons.append(f'目击记录 {frequency} 次 +{min(frequency * 2, 20)}')
                if c['health'] != 'healthy':
                    reasons.append('须先评估健康状态，不自动安排手术')
                priority.append({**c, 'score': score, 'reasons': reasons, 'defer': c['health'] != 'healthy'})
            priority.sort(key=lambda c: (c['defer'], -c['score'], c['id']))
            communities = sorted({c['community'] for c in cats_list})
            sightings_by_cat = dict(conn.execute('SELECT cat_id, COUNT(*) FROM sightings GROUP BY cat_id').fetchall())
            community_stats = []
            for community_name in communities:
                members = [c for c in cats_list if c['community'] == community_name]
                total = len(members)
                neutered_count = sum(c['neutered'] for c in members)
                urgent_count = sum(c['health'] == 'urgent' for c in members)
                sighting_count = sum(sightings_by_cat.get(c['id'], 0) for c in members)
                community_stats.append({
                    'community': community_name,
                    'total': total,
                    'neutered': neutered_count,
                    'unneutered': total - neutered_count,
                    'neuter_rate': round(neutered_count / total * 100, 1) if total else 0.0,
                    'urgent': urgent_count,
                    'sightings': sighting_count,
                })
            community_stats.sort(key=lambda item: (-item['total'], item['community']))
            return {'counts': counts, 'tnr': priority, 'alerts': alerts, 'communities': communities, 'community_stats': community_stats}

    @app.get('/api/report')
    def report():
        data = dashboard()
        clean = lambda value: str(value).replace('\n', ' ').replace('\r', ' ').replace('|', '／')
        lines = ['# 猫遇治理报告', '', f'生成时间（UTC）：{now()}', '', '本报告基于本地数据库实时记录与可解释规则自动生成（不调用大模型），供社区治理统计与行动参考。', '', '## 数据概览', '']
        for label, key in [('猫咪档案', 'cats'), ('已绝育', 'neutered'), ('目击记录', 'sightings'), ('待救助', 'open_rescues'), ('待审核领养', 'adoptions')]:
            lines.append(f'- {label}：{data["counts"][key]}')
        lines.extend(['', '## 社区网格统计', '', '| 社区网格 | 在册猫咪 | 已绝育 | 绝育覆盖率 | 待救助 | 目击记录 |', '| --- | --- | --- | --- | --- | --- |'])
        for item in data['community_stats']:
            lines.append(f'| {clean(item["community"])} | {item["total"]} | {item["neutered"]} | {item["neuter_rate"]}% | {item["urgent"]} | {item["sightings"]} |')
        if not data['community_stats']:
            lines.append('| 暂无数据 | 0 | 0 | 0.0% | 0 | 0 |')
        lines.extend(['', '## TNR 建议队列', '', '| 猫咪 | 社区 | 规则分 | 依据 |', '| --- | --- | --- | --- |'])
        for c in data['tnr']:
            lines.append(f'| {clean(c["name"])} | {clean(c["community"])} | {c["score"]} | {clean("；".join(c["reasons"]))} |')
        lines.extend(['', '## 待核查提醒', ''])
        lines.extend(f'- {clean(a["name"])}：{clean(a["message"])}' for a in data['alerts'])
        if not data['alerts']:
            lines.append('暂无触发规则的提醒。')
        lines.extend(['', '统计反映系统已录入数据；实际救助、绝育手术与领养审核需由志愿者和专业人员线下核实。', ''])
        return Response('\n'.join(lines), media_type='text/markdown; charset=utf-8', headers={'Content-Disposition': 'attachment; filename="maoyu-report.md"'})

    app.mount('/uploads', StaticFiles(directory=uploads), name='uploads')
    app.mount('/static', StaticFiles(directory=ROOT / 'app' / 'static'), name='static')

    @app.get('/')
    def index():
        return FileResponse(ROOT / 'app' / 'static' / 'index.html')

    return app


app = create_app()
