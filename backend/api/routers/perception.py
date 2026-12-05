"""Router domaine `perception`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["perception"])

from api.handlers.perception.perception_journal import perception_journal as _perception_journal
router.add_api_route(
    '/perception',
    _perception_journal,
    methods=['GET'],
    name='perception_journal',
)

from api.handlers.perception.perception_job_upsert import perception_job_upsert as _perception_job_upsert
router.add_api_route(
    '/perception',
    _perception_job_upsert,
    methods=['POST'],
    name='perception_job_upsert',
)

from api.handlers.perception.perception_run import perception_run as _perception_run
router.add_api_route(
    '/perception/run',
    _perception_run,
    methods=['POST'],
    name='perception_run',
)

from api.handlers.perception.perception_sensors_bootstrap import perception_sensors_bootstrap as _perception_sensors_bootstrap
router.add_api_route(
    '/perception/sensors/bootstrap',
    _perception_sensors_bootstrap,
    methods=['POST'],
    name='perception_sensors_bootstrap',
)

from api.handlers.perception.perception_alerts import perception_alerts as _perception_alerts
router.add_api_route(
    '/perception/alerts',
    _perception_alerts,
    methods=['GET'],
    name='perception_alerts',
)

from api.handlers.perception.perception_vision_observe import perception_vision_observe as _perception_vision_observe
router.add_api_route(
    '/perception/vision/observe',
    _perception_vision_observe,
    methods=['POST'],
    name='perception_vision_observe',
)

from api.handlers.perception.perception_vision_commit import perception_vision_commit as _perception_vision_commit
router.add_api_route(
    '/perception/vision/commit',
    _perception_vision_commit,
    methods=['POST'],
    name='perception_vision_commit',
)

from api.handlers.perception.perception_vision_list import perception_vision_list as _perception_vision_list
router.add_api_route(
    '/perception/vision/observations',
    _perception_vision_list,
    methods=['GET'],
    name='perception_vision_list',
)

from api.handlers.perception.perception_vision_analyze import perception_vision_analyze as _perception_vision_analyze
router.add_api_route(
    '/perception/vision/analyze',
    _perception_vision_analyze,
    methods=['POST'],
    name='perception_vision_analyze',
)

from api.handlers.perception.perception_vision_track import perception_vision_track as _perception_vision_track
router.add_api_route(
    '/perception/vision/track',
    _perception_vision_track,
    methods=['POST'],
    name='perception_vision_track',
)

from api.handlers.perception.perception_vision_tracks import perception_vision_tracks as _perception_vision_tracks
router.add_api_route(
    '/perception/vision/tracks',
    _perception_vision_tracks,
    methods=['GET'],
    name='perception_vision_tracks',
)

from api.handlers.perception.perception_vision_priors import perception_vision_priors as _perception_vision_priors
router.add_api_route(
    '/perception/vision/priors',
    _perception_vision_priors,
    methods=['GET'],
    name='perception_vision_priors',
)

from api.handlers.perception.perception_vision_scene import perception_vision_scene as _perception_vision_scene
router.add_api_route(
    '/perception/vision/scene',
    _perception_vision_scene,
    methods=['GET'],
    name='perception_vision_scene',
)

from api.handlers.perception.perception_vision_track_reanalyze import perception_vision_track_reanalyze as _perception_vision_track_reanalyze
router.add_api_route(
    '/perception/vision/track/{track_id}/reanalyze',
    _perception_vision_track_reanalyze,
    methods=['GET'],
    name='perception_vision_track_reanalyze',
)

from api.handlers.perception.perception_vision_stream import perception_vision_stream as _perception_vision_stream
router.add_websocket_route(
    '/perception/vision/stream',
    _perception_vision_stream,
    name='perception_vision_stream',
)

from api.handlers.perception.perception_alert_ack import perception_alert_ack as _perception_alert_ack
router.add_api_route(
    '/perception/alerts/{alert_id}/ack',
    _perception_alert_ack,
    methods=['POST'],
    name='perception_alert_ack',
)

from api.handlers.perception.perception_alerts_ack_all import perception_alerts_ack_all as _perception_alerts_ack_all
router.add_api_route(
    '/perception/alerts/ack-all',
    _perception_alerts_ack_all,
    methods=['POST'],
    name='perception_alerts_ack_all',
)

from api.handlers.perception.perception_job_delete import perception_job_delete as _perception_job_delete
router.add_api_route(
    '/perception/{job_id}',
    _perception_job_delete,
    methods=['DELETE'],
    name='perception_job_delete',
)

