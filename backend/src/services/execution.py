import logging

from sqlalchemy import select, update

from src.config.database import Session
from src.constants.workflow import RunStatus
from src.models.dataset import Dataset
from src.models.run import Run
from src.services.audit import record
from src.services.range_workflow import resume_run_ranges


def recover_jobs():
    with Session.begin() as session:
        session.execute(update(Run).where(Run.status == RunStatus.RUNNING).values(
            status=RunStatus.QUEUED, claim_token=None))


def claim():
    with Session.begin() as session:
        run = session.scalar(select(Run).where(Run.status == RunStatus.QUEUED)
                             .order_by(Run.id).limit(1).with_for_update(skip_locked=True))
        if run is None:
            return None
        run.status = RunStatus.RUNNING
        dataset = session.get(Dataset, run.dataset_id)
        record(session, 'run.started', run.id)
        return run.id, dataset.rows, run.settings


def _fail(run_id, error_message):
    with Session.begin() as session:
        run = session.get(Run, run_id)
        if run is None:
            return
        run.status = RunStatus.FAILED
        run.error = error_message
        record(session, 'run.' + run.status, run.id)


def execute(job):
    run_id, _rows, _settings = job
    try:
        # The service commits each resolved range finding before moving on, so
        # a later crash leaves checkpoints that a second worker can resume.
        with Session() as session:
            resume_run_ranges(session, run_id)
            run = session.get(Run, run_id)
            if run is not None:
                run.status = RunStatus.COMPLETED
                run.error = None
                record(session, 'run.' + RunStatus.COMPLETED, run.id)
                session.commit()
    except ValueError as error:
        _fail(run_id, str(error))
    except Exception:
        logging.getLogger(__name__).exception('计算运行 %s 失败', run_id)
        _fail(run_id, '计算遇到内部错误，请检查台账后重试。')
