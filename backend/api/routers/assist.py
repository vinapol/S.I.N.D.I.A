"""Router domaine `assist`."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from api._deps import *  # noqa: F403

router = APIRouter(tags=["assist"])

from api.handlers.assist.assist_themes import assist_themes as _assist_themes
router.add_api_route(
    '/assist/themes',
    _assist_themes,
    methods=['GET'],
    name='assist_themes',
)

from api.handlers.assist.assist_themes_apply import assist_themes_apply as _assist_themes_apply
router.add_api_route(
    '/assist/themes/apply',
    _assist_themes_apply,
    methods=['POST'],
    name='assist_themes_apply',
)

from api.handlers.assist.assist_daily_status import assist_daily_status as _assist_daily_status
router.add_api_route(
    '/assist/daily/status',
    _assist_daily_status,
    methods=['GET'],
    name='assist_daily_status',
)

from api.handlers.assist.assist_daily_ensure import assist_daily_ensure as _assist_daily_ensure
router.add_api_route(
    '/assist/daily/ensure',
    _assist_daily_ensure,
    methods=['POST'],
    name='assist_daily_ensure',
)

from api.handlers.assist.assist_daily_run_pack import assist_daily_run_pack as _assist_daily_run_pack
router.add_api_route(
    '/assist/daily/run-pack',
    _assist_daily_run_pack,
    methods=['POST'],
    name='assist_daily_run_pack',
)

from api.handlers.assist.assist_veille_apply import assist_veille_apply as _assist_veille_apply
router.add_api_route(
    '/assist/veille/apply',
    _assist_veille_apply,
    methods=['POST'],
    name='assist_veille_apply',
)

from api.handlers.assist.assist_briefing_status import assist_briefing_status as _assist_briefing_status
router.add_api_route(
    '/assist/briefing/status',
    _assist_briefing_status,
    methods=['GET'],
    name='assist_briefing_status',
)

from api.handlers.assist.assist_briefing_announce import assist_briefing_announce as _assist_briefing_announce
router.add_api_route(
    '/assist/briefing/announce',
    _assist_briefing_announce,
    methods=['POST'],
    name='assist_briefing_announce',
)

from api.handlers.assist.assist_digest_status import assist_digest_status as _assist_digest_status
router.add_api_route(
    '/assist/digest/status',
    _assist_digest_status,
    methods=['GET'],
    name='assist_digest_status',
)

from api.handlers.assist.assist_digest_run import assist_digest_run as _assist_digest_run
router.add_api_route(
    '/assist/digest/run',
    _assist_digest_run,
    methods=['POST'],
    name='assist_digest_run',
)

from api.handlers.assist.assist_digest_morning import assist_digest_morning as _assist_digest_morning
router.add_api_route(
    '/assist/digest/morning',
    _assist_digest_morning,
    methods=['POST'],
    name='assist_digest_morning',
)

from api.handlers.assist.assist_digest_evening import assist_digest_evening as _assist_digest_evening
router.add_api_route(
    '/assist/digest/evening',
    _assist_digest_evening,
    methods=['POST'],
    name='assist_digest_evening',
)

from api.handlers.assist.assist_mail_send import assist_mail_send as _assist_mail_send
router.add_api_route(
    '/assist/mail/send',
    _assist_mail_send,
    methods=['POST'],
    name='assist_mail_send',
)

from api.handlers.assist.assist_mail_threads import assist_mail_threads as _assist_mail_threads
router.add_api_route(
    '/assist/mail/threads',
    _assist_mail_threads,
    methods=['GET'],
    name='assist_mail_threads',
)

from api.handlers.assist.assist_mail_relances import assist_mail_relances as _assist_mail_relances
router.add_api_route(
    '/assist/mail/relances',
    _assist_mail_relances,
    methods=['GET'],
    name='assist_mail_relances',
)

from api.handlers.assist.assist_mail_sync import assist_mail_sync as _assist_mail_sync
router.add_api_route(
    '/assist/mail/sync',
    _assist_mail_sync,
    methods=['POST'],
    name='assist_mail_sync',
)

from api.handlers.assist.assist_mail_snooze import assist_mail_snooze as _assist_mail_snooze
router.add_api_route(
    '/assist/mail/threads/{thread_id}/snooze',
    _assist_mail_snooze,
    methods=['POST'],
    name='assist_mail_snooze',
)

from api.handlers.assist.assist_mail_close import assist_mail_close as _assist_mail_close
router.add_api_route(
    '/assist/mail/threads/{thread_id}/close',
    _assist_mail_close,
    methods=['POST'],
    name='assist_mail_close',
)

from api.handlers.assist.assist_codeur_suivi import assist_codeur_suivi as _assist_codeur_suivi
router.add_api_route(
    '/assist/codeur/suivi',
    _assist_codeur_suivi,
    methods=['GET'],
    name='assist_codeur_suivi',
)

from api.handlers.assist.assist_codeur_suivi_close import assist_codeur_suivi_close as _assist_codeur_suivi_close
router.add_api_route(
    '/assist/codeur/suivi/{item_id}/close',
    _assist_codeur_suivi_close,
    methods=['POST'],
    name='assist_codeur_suivi_close',
)

from api.handlers.assist.assist_mail_triage_run import assist_mail_triage_run as _assist_mail_triage_run
router.add_api_route(
    '/assist/mail/triage/run',
    _assist_mail_triage_run,
    methods=['POST'],
    name='assist_mail_triage_run',
)

from api.handlers.assist.assist_mail_triage_train_full import assist_mail_triage_train_full as _assist_mail_triage_train_full
router.add_api_route(
    '/assist/mail/triage/train-full',
    _assist_mail_triage_train_full,
    methods=['POST'],
    name='assist_mail_triage_train_full',
)

from api.handlers.assist.assist_mail_triage_list import assist_mail_triage_list as _assist_mail_triage_list
router.add_api_route(
    '/assist/mail/triage',
    _assist_mail_triage_list,
    methods=['GET'],
    name='assist_mail_triage_list',
)

from api.handlers.assist.assist_mail_triage_guess import assist_mail_triage_guess as _assist_mail_triage_guess
router.add_api_route(
    '/assist/mail/triage/{item_id}/guess',
    _assist_mail_triage_guess,
    methods=['POST'],
    name='assist_mail_triage_guess',
)

from api.handlers.assist.assist_mail_triage_brief import assist_mail_triage_brief as _assist_mail_triage_brief
router.add_api_route(
    '/assist/mail/triage/brief',
    _assist_mail_triage_brief,
    methods=['GET'],
    name='assist_mail_triage_brief',
)

from api.handlers.assist.assist_mail_triage_apply import assist_mail_triage_apply as _assist_mail_triage_apply
router.add_api_route(
    '/assist/mail/triage/apply',
    _assist_mail_triage_apply,
    methods=['POST'],
    name='assist_mail_triage_apply',
)

from api.handlers.assist.assist_mail_triage_learn import assist_mail_triage_learn as _assist_mail_triage_learn
router.add_api_route(
    '/assist/mail/triage/learn',
    _assist_mail_triage_learn,
    methods=['POST'],
    name='assist_mail_triage_learn',
)

from api.handlers.assist.assist_mail_triage_purge_noise import assist_mail_triage_purge_noise as _assist_mail_triage_purge_noise
router.add_api_route(
    '/assist/mail/triage/purge-noise',
    _assist_mail_triage_purge_noise,
    methods=['POST'],
    name='assist_mail_triage_purge_noise',
)

from api.handlers.assist.assist_mail_triage_reject import assist_mail_triage_reject as _assist_mail_triage_reject
router.add_api_route(
    '/assist/mail/triage/reject',
    _assist_mail_triage_reject,
    methods=['POST'],
    name='assist_mail_triage_reject',
)

from api.handlers.assist.assist_projects_list import assist_projects_list as _assist_projects_list
router.add_api_route(
    '/assist/projects',
    _assist_projects_list,
    methods=['GET'],
    name='assist_projects_list',
)

from api.handlers.assist.assist_projects_create import assist_projects_create as _assist_projects_create
router.add_api_route(
    '/assist/projects',
    _assist_projects_create,
    methods=['POST'],
    name='assist_projects_create',
)

from api.handlers.assist.assist_projects_clear import assist_projects_clear as _assist_projects_clear
router.add_api_route(
    '/assist/projects/deactivate',
    _assist_projects_clear,
    methods=['POST'],
    name='assist_projects_clear',
)

from api.handlers.assist.assist_projects_activate import assist_projects_activate as _assist_projects_activate
router.add_api_route(
    '/assist/projects/{project_id}/activate',
    _assist_projects_activate,
    methods=['POST'],
    name='assist_projects_activate',
)

from api.handlers.assist.assist_projects_delete import assist_projects_delete as _assist_projects_delete
router.add_api_route(
    '/assist/projects/{project_id}',
    _assist_projects_delete,
    methods=['DELETE'],
    name='assist_projects_delete',
)

from api.handlers.assist.assist_code_propose import assist_code_propose as _assist_code_propose
router.add_api_route(
    '/assist/code/propose',
    _assist_code_propose,
    methods=['POST'],
    name='assist_code_propose',
)

from api.handlers.assist.assist_code_compose import assist_code_compose as _assist_code_compose
router.add_api_route(
    '/assist/code/compose',
    _assist_code_compose,
    methods=['POST'],
    name='assist_code_compose',
)

from api.handlers.assist.assist_code_compose_retry import assist_code_compose_retry as _assist_code_compose_retry
router.add_api_route(
    '/assist/code/compose/retry',
    _assist_code_compose_retry,
    methods=['POST'],
    name='assist_code_compose_retry',
)

from api.handlers.assist.assist_code_apply_test import assist_code_apply_test as _assist_code_apply_test
router.add_api_route(
    '/assist/code/apply-test',
    _assist_code_apply_test,
    methods=['POST'],
    name='assist_code_apply_test',
)

from api.handlers.assist.assist_code_apply import assist_code_apply as _assist_code_apply
router.add_api_route(
    '/assist/code/apply',
    _assist_code_apply,
    methods=['POST'],
    name='assist_code_apply',
)

from api.handlers.assist.assist_code_discard import assist_code_discard as _assist_code_discard
router.add_api_route(
    '/assist/code/discard',
    _assist_code_discard,
    methods=['POST'],
    name='assist_code_discard',
)

from api.handlers.assist.assist_code_test import assist_code_test as _assist_code_test
router.add_api_route(
    '/assist/code/test',
    _assist_code_test,
    methods=['POST'],
    name='assist_code_test',
)

from api.handlers.assist.assist_tool_requests_list import assist_tool_requests_list as _assist_tool_requests_list
router.add_api_route(
    '/assist/tools/requests',
    _assist_tool_requests_list,
    methods=['GET'],
    name='assist_tool_requests_list',
)

from api.handlers.assist.assist_tool_requests_create import assist_tool_requests_create as _assist_tool_requests_create
router.add_api_route(
    '/assist/tools/requests',
    _assist_tool_requests_create,
    methods=['POST'],
    name='assist_tool_requests_create',
)

from api.handlers.assist.assist_tool_requests_decide import assist_tool_requests_decide as _assist_tool_requests_decide
router.add_api_route(
    '/assist/tools/requests/{request_id}/decide',
    _assist_tool_requests_decide,
    methods=['POST'],
    name='assist_tool_requests_decide',
)

from api.handlers.assist.assist_tool_requests_fulfill import assist_tool_requests_fulfill as _assist_tool_requests_fulfill
router.add_api_route(
    '/assist/tools/requests/{request_id}/fulfill',
    _assist_tool_requests_fulfill,
    methods=['POST'],
    name='assist_tool_requests_fulfill',
)

from api.handlers.assist.assist_tool_requests_spec import assist_tool_requests_spec as _assist_tool_requests_spec
router.add_api_route(
    '/assist/tools/requests/{request_id}/spec',
    _assist_tool_requests_spec,
    methods=['GET'],
    name='assist_tool_requests_spec',
)

from api.handlers.assist.assist_tools_inbox_rebuild import assist_tools_inbox_rebuild as _assist_tools_inbox_rebuild
router.add_api_route(
    '/assist/tools/inbox/rebuild',
    _assist_tools_inbox_rebuild,
    methods=['POST'],
    name='assist_tools_inbox_rebuild',
)

from api.handlers.assist.assist_tools_explore import assist_tools_explore as _assist_tools_explore
router.add_api_route(
    '/assist/tools/explore',
    _assist_tools_explore,
    methods=['POST'],
    name='assist_tools_explore',
)

from api.handlers.assist.assist_git_status import assist_git_status as _assist_git_status
router.add_api_route(
    '/assist/git/status',
    _assist_git_status,
    methods=['GET'],
    name='assist_git_status',
)

from api.handlers.assist.assist_git_token import assist_git_token as _assist_git_token
router.add_api_route(
    '/assist/git/token',
    _assist_git_token,
    methods=['POST'],
    name='assist_git_token',
)

from api.handlers.assist.assist_git_repos import assist_git_repos as _assist_git_repos
router.add_api_route(
    '/assist/git/repos',
    _assist_git_repos,
    methods=['GET'],
    name='assist_git_repos',
)

from api.handlers.assist.assist_git_clone import assist_git_clone as _assist_git_clone
router.add_api_route(
    '/assist/git/clone',
    _assist_git_clone,
    methods=['POST'],
    name='assist_git_clone',
)

from api.handlers.assist.assist_git_pr import assist_git_pr as _assist_git_pr
router.add_api_route(
    '/assist/git/pr',
    _assist_git_pr,
    methods=['POST'],
    name='assist_git_pr',
)

