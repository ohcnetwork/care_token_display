from care.emr.models import Token
from care.emr.models.scheduling.schedule import SchedulableResource
from care.emr.resources.scheduling.schedule.spec import SchedulableResourceTypeOptions
from care.users.models import User


def fmt_user_name(obj: User) -> str:
    parts = [obj.prefix, obj.first_name, obj.last_name, obj.suffix]
    return " ".join(filter(None, parts))


def fmt_schedule_resource_name(obj: SchedulableResource) -> str:
    if obj.resource_type == SchedulableResourceTypeOptions.practitioner.value:
        return fmt_user_name(obj.user)
    if obj.resource_type == SchedulableResourceTypeOptions.healthcare_service.value:
        return obj.healthcare_service.name
    if obj.resource_type == SchedulableResourceTypeOptions.location.value:
        return obj.location.name
    raise ValueError("Invalid resource type")


def fmt_token_number(token: Token) -> str:
    return f"{token.category.shorthand}-{token.number:03d}"


def fmt_wait(minutes: int) -> str:
    if minutes <= 0:
        return "Next"
    hours, minutes = divmod(minutes, 60)
    parts = [f"{hours} h" if hours else None, f"{minutes} min" if minutes else None]
    return " ".join(["About", *filter(None, parts)])
