"""EC2 Auto-Start Service.

Checks the coordinator database for pending jobs and starts
the Nitro EC2 instance if needed. Triggered by EventBridge schedule.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, Any

import boto3
import psycopg2

from src.config.settings import Settings

logger = logging.getLogger(__name__)

# Job statuses that mean "work to do"
ACTIVE_STATUSES = ('pending', 'queued', 'cloned', 'ai_approved')


def handle_ec2_autostart(settings: Settings) -> Dict[str, Any]:
    """Check for pending jobs and start EC2 if needed.

    Args:
        settings: Application settings with EC2 and DB config.

    Returns:
        Dict with action taken and details.
    """
    if not settings.ec2_instance_id:
        logger.error("EC2_INSTANCE_ID not configured")
        return {'action': 'error', 'reason': 'ec2_instance_id_not_set'}

    if not settings.coordinator_database_url:
        logger.error("COORDINATOR_DATABASE_URL not configured")
        return {'action': 'error', 'reason': 'coordinator_database_url_not_set'}

    # Step 1: Check for pending jobs
    pending_count = _get_pending_job_count(settings.coordinator_database_url)
    logger.info(f"Pending jobs: {pending_count}")

    if pending_count == 0:
        logger.info("No pending jobs. Doing nothing.")
        return {'action': 'none', 'reason': 'no_pending_jobs'}

    # Step 2: Check EC2 state
    ec2 = boto3.client('ec2', region_name=settings.ec2_region)
    state = _get_instance_state(ec2, settings.ec2_instance_id)
    logger.info(f"Instance {settings.ec2_instance_id} state: {state}")

    if state == 'running':
        logger.info("Instance already running.")
        return {'action': 'none', 'reason': 'already_running', 'pending_jobs': pending_count}

    if state == 'stopped':
        boot_requested_at = datetime.now(timezone.utc).isoformat()
        logger.info(f"Starting instance {settings.ec2_instance_id} at {boot_requested_at}...")
        ec2.start_instances(InstanceIds=[settings.ec2_instance_id])
        logger.info(f"Instance {settings.ec2_instance_id} start initiated.")
        # Record boot_requested_at on pending jobs so coordinator can compute boot time
        _stamp_boot_requested(settings.coordinator_database_url, boot_requested_at)
        return {'action': 'started', 'instance_id': settings.ec2_instance_id, 'pending_jobs': pending_count, 'boot_requested_at': boot_requested_at}

    # Instance in transition state (pending, stopping, etc.)
    logger.info(f"Instance in '{state}' state. Waiting.")
    return {'action': 'none', 'reason': f'instance_{state}'}


def _get_pending_job_count(database_url: str) -> int:
    """Check coordinator database for jobs that need processing."""
    try:
        conn = psycopg2.connect(database_url)
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM job_requests WHERE status IN %s",
            (ACTIVE_STATUSES,)
        )
        count = cur.fetchone()[0]
        cur.close()
        conn.close()
        return count
    except Exception as e:
        logger.error(f"Database error: {e}")
        return 0


def _stamp_boot_requested(database_url: str, boot_requested_at: str) -> None:
    """Write boot_requested_at into a lightweight boot_events table for timing."""
    try:
        conn = psycopg2.connect(database_url)
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE IF NOT EXISTS boot_events ("
            "  id SERIAL PRIMARY KEY,"
            "  boot_requested_at TIMESTAMPTZ NOT NULL,"
            "  boot_ready_at TIMESTAMPTZ,"
            "  boot_duration_ms INTEGER"
            ")"
        )
        cur.execute(
            "INSERT INTO boot_events (boot_requested_at) VALUES (%s)",
            (boot_requested_at,)
        )
        conn.commit()
        cur.close()
        conn.close()
        logger.info(f"Recorded boot_requested_at: {boot_requested_at}")
    except Exception as e:
        logger.warning(f"Failed to record boot timestamp: {e}")


def _get_instance_state(ec2_client, instance_id: str) -> str:
    """Get current EC2 instance state."""
    response = ec2_client.describe_instances(InstanceIds=[instance_id])
    return response['Reservations'][0]['Instances'][0]['State']['Name']