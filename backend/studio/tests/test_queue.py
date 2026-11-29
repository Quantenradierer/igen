import pytest
from constance.test import override_config
from django.contrib.auth.models import User

from studio.models import Job
from studio.queue import claim_jobs


@pytest.fixture
def users(db):
    return User.objects.create_user("a"), User.objects.create_user("b")


@override_config(MJ_MAX_CONCURRENT=3, MJ_MAX_CONCURRENT_PER_USER=2)
def test_claim_respects_global_and_per_user_limits(users):
    a, b = users
    a_jobs = [Job.objects.create(user=a, kind="shorten") for _ in range(3)]
    b_job = Job.objects.create(user=b, kind="shorten")

    claimed = claim_jobs()
    assert claimed == [a_jobs[0].pk, a_jobs[1].pk, b_job.pk]  # a's third job waits for fairness
    assert claim_jobs() == []

    Job.objects.filter(pk=a_jobs[0].pk).update(status=Job.Status.COMPLETED)
    assert claim_jobs() == [a_jobs[2].pk]
