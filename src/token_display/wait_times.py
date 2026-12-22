from math import ceil

from care.emr.models import Token
from care.emr.models.scheduling.token import TokenQueue
from django.utils import timezone

from token_display.settings import plugin_settings
from token_display.utils import fmt_schedule_resource_name, fmt_token_number, fmt_wait

try:
    from care.emr.utils.queue_wait_time import estimate_queue_wait
except ImportError:
    # CARE versions without wait estimates show the board without waiting patients.
    estimate_queue_wait = None

# More lines than this cannot be read from across a waiting room, so the
# number of tokens per resource goes down as the board covers more resources.
MAX_LINES = 24


def get_wait_times(sub_queues) -> dict | None:
    """
    The next waiting tokens of each resource behind the given sub-queues, from
    its primary queue of today. None when there is nobody to show.
    """
    if estimate_queue_wait is None:
        return None

    resources = list({sub_queue.resource_id: sub_queue.resource for sub_queue in sub_queues}.values())
    if not resources:
        return None
    limit = min(plugin_settings.WAIT_TIMES_TOKENS_PER_RESOURCE, max(MAX_LINES // len(resources) - 1, 1))

    waiting_lists = []
    for resource in resources:
        queue = TokenQueue.objects.filter(resource=resource, date=timezone.localdate(), is_primary=True).first()
        queue_wait = estimate_queue_wait(queue) if queue else None
        if not queue_wait:
            continue
        next_waits = dict(list(queue_wait.tokens.items())[:limit])
        tokens = Token.objects.filter(pk__in=next_waits).select_related("category").in_bulk()
        if tokens:
            waiting_lists.append(
                {
                    "resource_name": fmt_schedule_resource_name(resource),
                    "tokens": [
                        {"number": fmt_token_number(tokens[pk]), "wait": fmt_wait(wait.estimated_wait_minutes)}
                        for pk, wait in next_waits.items()
                        if pk in tokens
                    ],
                }
            )
    if not waiting_lists:
        return None

    show_names = len(resources) > 1
    # Half a line for the space around each list
    lines_per_list = max(len(waiting["tokens"]) for waiting in waiting_lists) + show_names + 0.5
    return {
        "lists": waiting_lists,
        "show_names": show_names,
        "updated_at": timezone.now(),
        # The template sizes the text from the number of lines, in one column
        # of lists or in two.
        "lines": ceil(lines_per_list * len(waiting_lists)),
        "lines_in_two_columns": ceil(lines_per_list * ceil(len(waiting_lists) / 2)),
    }
