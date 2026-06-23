# Real-Time Alert System
## Spinning Mill Quality Monitoring Platform

## 1. Alert System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    ALERT SYSTEM ARCHITECTURE                      │
└─────────────────────────────────────────────────────────────────┘

┌──────────────────┐
│  Sample Stream   │ (MQTT)
│  (TimescaleDB)   │
└────────┬─────────┘
         │
         ▼
┌──────────────────────────────────────────────────────────────────┐
│  RULE ENGINE (Redis Streams / Apache Flink)                       │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │  Rule 1: CV_HIGH - CV% > limit for 1 lot                   │  │
│  │  Rule 2: CV_CRIT - CV% > 1.5× limit OR 3 consecutive FAIL  │  │
│  │  Rule 3: G_DRIFT - |G% - 100| > 1.5 for 3 lots            │  │
│  │  Rule 4: MACHINE_UNSTABLE - σ trend rising > 25% over 8h   │  │
│  │  Rule 5: SCALE_OFFLINE - No data > 10 min during shift      │  │
│  │  Rule 6: REPEAT_FAILURE - 3+ FAIL in last 5 lots           │  │
│  │  Rule 7: OUTLIER_DETECTED - Δ > 4σ from rolling mean       │  │
│  └────────────────────────────────────────────────────────────┘  │
└────────┬─────────────────────────────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────────────────────────────────┐
│  ALERT GENERATOR                                                 │
│  - Deduplication (5 min window)                                  │
│  - Severity classification                                       │
│  - Context enrichment (machine history, operator, shift)         │
│  - Correlation with maintenance tickets                          │
└────────┬─────────────────────────────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────────────────────────────────┐
│  NOTIFICATION DISPATCHER                                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   MQTT      │  │    Push     │  │         SMS             │  │
│  │  (Operator  │  │ (Supervisor │  │   (Twilio/Vonage)       │  │
│  │   Screen)   │  │   Mobile)   │  │                         │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Email     │  │   Andon     │  │    Webhook              │  │
│  │  (SendGrid) │  │   Light     │  │  (ERP/CMMS)             │  │
│  │             │  │   (GPIO)    │  │                         │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└────────┬─────────────────────────────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────────────────────────────────┐
│  ALERT STORE (PostgreSQL)                                        │
│  - Alert history                                                 │
│  - Acknowledgment tracking                                       │
│  - Escalation state machine                                      │
│  - Resolution tracking                                           │
└──────────────────────────────────────────────────────────────────┘
```

## 2. Alert Rules

### 2.1 Rule Definitions

```yaml
# alerts/rules.yaml

rules:
  # Rule 1: CV% exceeds limit
  - id: CV_HIGH
    name: "CV% Above Limit"
    description: "Coefficient of variation exceeds department limit"
    severity: WARN
    condition:
      metric: cv_pct
      operator: ">"
      threshold: "{{ dept.cv_limit }}"
      window: 1  # lot
    channels:
      - operator_screen
      - supervisor_push
    escalation:
      - delay: 5m
        if_unacked: true
        channels: [sms]
      - delay: 15m
        if_unacked: true
        channels: [call, email]

  # Rule 2: CV% critically high
  - id: CV_CRIT
    name: "CV% Critically High"
    description: "CV% exceeds 1.5× limit OR 3 consecutive failures"
    severity: CRITICAL
    condition:
      or:
        - metric: cv_pct
          operator: ">"
          threshold: "{{ dept.cv_limit * 1.5 }}"
        - consecutive_fails: 3
          metric: verdict
          value: FAIL
    channels:
      - operator_screen
      - supervisor_push
      - sms
      - andon_light
    escalation:
      - delay: 5m
        if_unacked: true
        channels: [call]
      - delay: 15m
        if_unacked: true
        channels: [email_vp]

  # Rule 3: G% drift
  - id: G_DRIFT
    name: "Grade % Drift"
    description: "G% deviates significantly from 100% over multiple lots"
    severity: WARN
    condition:
      metric: g_pct
      operator: "not between"
      threshold: ["{{ 100 - 1.5 }}", "{{ 100 + 1.5 }}"]
      consecutive: 3
    channels:
      - supervisor_push
    escalation: []

  # Rule 4: Machine unstable
  - id: MACHINE_UNSTABLE
    name: "Machine Quality Unstable"
    description: "Standard deviation trend rising > 25% over 8 hours"
    severity: WARN
    condition:
      metric: sd_trend
      operator: ">"
      threshold: 0.25
      window: 8h
    channels:
      - supervisor_push
      - maintenance_ticket
    escalation: []

  # Rule 5: Scale offline
  - id: SCALE_OFFLINE
    name: "Scale Offline"
    description: "No samples received for 10 minutes during shift"
    severity: CRITICAL
    condition:
      metric: samples_received
      operator: "=="
      threshold: 0
      window: 10m
      active_hours: "shift_time"
    channels:
      - operator_screen
      - supervisor_push
      - sms
      - it_team
    escalation:
      - delay: 5m
        if_unacked: true
        channels: [call_supervisor]

  # Rule 6: Repeat failure
  - id: REPEAT_FAILURE
    name: "Repeat Lot Failure"
    description: "3 or more consecutive FAIL verdicts on same machine"
    severity: CRITICAL
    condition:
      consecutive_fails: 3
      metric: verdict
      value: FAIL
      group_by: machine_id
    channels:
      - supervisor_push
      - sms
      - andon_light
      - maintenance_ticket
    escalation:
      - delay: 5m
        if_unacked: true
        channels: [call_engineering]

  # Rule 7: Outlier detected
  - id: OUTLIER_DETECTED
    name: "Statistical Outlier"
    description: "Sample weight deviates > 4σ from rolling mean"
    severity: WARN
    condition:
      metric: z_score
      operator: ">"
      threshold: 4.0
    channels:
      - operator_screen
    escalation: []

  # Rule 8: Lot completion
  - id: LOT_COMPLETE
    name: "Lot Completed"
    description: "Lot reached target sample count"
    severity: INFO
    condition:
      metric: sample_count_actual
      operator: ">="
      threshold: "{{ lot.sample_count_target }}"
    channels:
      - supervisor_push
    escalation: []

  # Rule 9: Quality deterioration trend
  - id: QUALITY_TREND_DOWN
    name: "Quality Deteriorating"
    description: "CV% trend increasing over last 10 lots (Theil-Sen slope > 0.01)"
    severity: WARN
    condition:
      metric: cv_trend_slope
      operator: ">"
      threshold: 0.01
      window: 10lots
    channels:
      - supervisor_push
      - qa_dashboard
    escalation: []
```

### 2.2 Rule Evaluation Logic

```python
# backend/alert-service/app/rule_engine.py

from typing import Dict, List, Any
from datetime import datetime, timedelta
import numpy as np
from scipy import stats

class RuleEngine:
    """Evaluates alert rules against incoming data"""

    def __init__(self, db, redis_client):
        self.db = db
        self.redis = redis_client
        self.rules = self._load_rules()

    def _load_rules(self) -> List[Dict]:
        """Load rules from configuration"""
        # In production, load from database or config file
        return [
            {
                "id": "CV_HIGH",
                "severity": "WARN",
                "condition": self._check_cv_high,
                "channels": ["operator_screen", "supervisor_push"],
                "deduplication_window": 300  # 5 minutes
            },
            {
                "id": "CV_CRIT",
                "severity": "CRITICAL",
                "condition": self._check_cv_critical,
                "channels": ["operator_screen", "supervisor_push", "sms", "andon"],
                "deduplication_window": 600  # 10 minutes
            },
            # ... more rules
        ]

    async def evaluate(self, sample: Dict) -> List[Dict]:
        """
        Evaluate all rules against new sample
        Returns list of triggered alerts
        """
        triggered_alerts = []

        for rule in self.rules:
            # Check deduplication
            if await self._is_duplicate(rule, sample):
                continue

            # Evaluate condition
            if await rule["condition"](sample):
                alert = await self._create_alert(rule, sample)
                triggered_alerts.append(alert)

        return triggered_alerts

    async def _check_cv_high(self, sample: Dict) -> bool:
        """Check if CV% exceeds limit"""
        lot_id = sample["lot_id"]

        # Get current lot quality
        quality = await self.db.get_lot_quality(lot_id)

        if not quality:
            return False

        # Get department limit
        dept_limit = await self.db.get_department_cv_limit(sample["machine_id"])

        return quality["cv_pct"] > dept_limit

    async def _check_cv_critical(self, sample: Dict) -> bool:
        """Check if CV% critically high OR 3 consecutive failures"""
        lot_id = sample["lot_id"]
        machine_id = sample["machine_id"]

        # Check CV% threshold (1.5× limit)
        quality = await self.db.get_lot_quality(lot_id)
        dept_limit = await self.db.get_department_cv_limit(machine_id)

        if quality and quality["cv_pct"] > dept_limit * 1.5:
            return True

        # Check consecutive failures
        recent_lots = await self.db.get_recent_lots(machine_id, limit=3)
        if len(recent_lots) >= 3:
            all_failed = all(lot["verdict"] == "FAIL" for lot in recent_lots)
            if all_failed:
                return True

        return False

    async def _check_g_drift(self, sample: Dict) -> bool:
        """Check if G% drifting from 100%"""
        machine_id = sample["machine_id"]

        # Get last 3 lots
        recent_lots = await self.db.get_recent_lots(machine_id, limit=3)

        if len(recent_lots) < 3:
            return False

        # Check if all G% outside acceptable range
        for lot in recent_lots:
            g_pct = lot["g_pct"]
            if 98.5 <= g_pct <= 101.5:  # Within ±1.5%
                return False

        return True

    async def _check_machine_unstable(self, sample: Dict) -> bool:
        """Check if machine quality deteriorating over 8 hours"""
        machine_id = sample["machine_id"]

        # Get samples from last 8 hours
        eight_hours_ago = datetime.utcnow() - timedelta(hours=8)
        samples = await self.db.get_samples(machine_id, since=eight_hours_ago)

        if len(samples) < 10:
            return False

        # Calculate rolling SD trend using Theil-Sen
        weights = [s["weight_g"] for s in samples]
        window_size = 10
        sd_trends = []

        for i in range(len(weights) - window_size + 1):
            window = weights[i:i + window_size]
            sd = np.std(window, ddof=1)
            sd_trends.append(sd)

        if len(sd_trends) < 2:
            return False

        # Calculate trend slope
        x = np.arange(len(sd_trends))
        slope, _, _, _ = stats.theilslopes(sd_trends, x)

        # Rising trend > 25%
        return slope > 0.25

    async def _check_scale_offline(self, sample: Dict) -> bool:
        """Check if scale has gone offline"""
        machine_id = sample["machine_id"]

        # Get last sample timestamp
        last_sample = await self.db.get_last_sample(machine_id)

        if not last_sample:
            return True

        # Check if > 10 minutes since last sample
        time_since_last = datetime.utcnow() - last_sample["ts"]
        return time_since_last > timedelta(minutes=10)

    async def _is_duplicate(self, rule: Dict, sample: Dict) -> bool:
        """Check if alert was recently triggered (deduplication)"""
        key = f"alert:{rule['id']}:{sample['machine_id']}"

        # Check Redis for recent alert
        last_alert = await self.redis.get(key)

        if last_alert:
            last_time = datetime.fromisoformat(last_alert)
            if datetime.utcnow() - last_time < timedelta(seconds=rule["deduplication_window"]):
                return True

        # Set new timestamp
        await self.redis.setex(key, rule["deduplication_window"], datetime.utcnow().isoformat())

        return False

    async def _create_alert(self, rule: Dict, sample: Dict) -> Dict:
        """Create alert from triggered rule"""
        alert = {
            "id": self._generate_alert_id(),
            "rule_id": rule["id"],
            "severity": rule["severity"],
            "machine_id": sample["machine_id"],
            "lot_id": sample.get("lot_id"),
            "title": rule["name"],
            "description": rule["description"],
            "context": {
                "sample": sample,
                "triggered_at": datetime.utcnow().isoformat()
            },
            "status": "open",
            "escalation_level": 0,
            "created_at": datetime.utcnow().isoformat()
        }

        # Save to database
        await self.db.insert_alert(alert)

        return alert

    def _generate_alert_id(self) -> str:
        """Generate unique alert ID"""
        return f"ALT-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{np.random.randint(1000, 9999)}"
```

## 3. Notification Dispatcher

```python
# backend/alert-service/app/notification_dispatcher.py

from abc import ABC, abstractmethod
from typing import Dict, List
import httpx
from twilio.rest import Client as TwilioClient
import logging

logger = logging.getLogger(__name__)


class NotificationChannel(ABC):
    """Base class for notification channels"""

    @abstractmethod
    async def send(self, alert: Dict, recipient: str) -> bool:
        """Send notification"""
        pass


class OperatorScreenChannel(NotificationChannel):
    """Send alert to operator's tablet via MQTT"""

    def __init__(self, mqtt_client):
        self.mqtt = mqtt_client

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Publish alert to MQTT topic for operator screen"""
        try:
            topic = f"mill/{alert['mill_id']}/dept/{alert['dept_id']}/machine/{alert['machine_id']}/alert"

            payload = {
                "alert_id": alert["id"],
                "severity": alert["severity"],
                "code": alert["rule_id"],
                "title": alert["title"],
                "message": alert["description"],
                "timestamp": alert["created_at"]
            }

            result = self.mqtt.publish(topic, payload=str(payload), qos=2)
            return result.rc == 0

        except Exception as e:
            logger.error(f"Failed to send to operator screen: {e}")
            return False


class SupervisorPushChannel(NotificationChannel):
    """Send push notification to supervisor's mobile app"""

    def __init__(self, fcm_api_key: str):
        self.fcm_api_key = fcm_api_key
        self.fcm_url = "https://fcm.googleapis.com/fcm/send"

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Send Firebase Cloud Messaging push notification"""
        try:
            headers = {
                "Authorization": f"key={self.fcm_api_key}",
                "Content-Type": "application/json"
            }

            payload = {
                "to": recipient,  # FCM token
                "notification": {
                    "title": f"{alert['severity']}: {alert['title']}",
                    "body": alert["description"],
                    "sound": "default",
                    "priority": "high"
                },
                "data": {
                    "alert_id": alert["id"],
                    "machine_id": alert["machine_id"],
                    "severity": alert["severity"],
                    "rule_id": alert["rule_id"]
                }
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.fcm_url,
                    headers=headers,
                    json=payload,
                    timeout=5
                )

            return response.status_code == 200

        except Exception as e:
            logger.error(f"Failed to send push notification: {e}")
            return False


class SMSChannel(NotificationChannel):
    """Send SMS via Twilio"""

    def __init__(self, account_sid: str, auth_token: str, from_number: str):
        self.client = TwilioClient(account_sid, auth_token)
        self.from_number = from_number

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Send SMS notification"""
        try:
            message = self.client.messages.create(
                body=f"ALERT [{alert['severity']}]: {alert['title']}\n\n"
                     f"{alert['description']}\n\n"
                     f"Machine: {alert['machine_id']}\n"
                     f"Time: {alert['created_at']}\n\n"
                     f"Acknowledge: https://platform.example.com/alerts/{alert['id']}",
                from_=self.from_number,
                to=recipient  # +1234567890
            )

            logger.info(f"SMS sent to {recipient}: {message.sid}")
            return True

        except Exception as e:
            logger.error(f"Failed to send SMS: {e}")
            return False


class AndonLightChannel(NotificationChannel):
    """Control physical Andon light via GPIO"""

    def __init__(self, gpio_controller):
        self.gpio = gpio_controller

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Activate Andon light"""
        try:
            machine_id = alert["machine_id"]
            severity = alert["severity"]

            # Map severity to light color
            color_map = {
                "INFO": "green",
                "WARN": "yellow",
                "CRITICAL": "red"
            }

            color = color_map.get(severity, "green")

            # Activate light (GPIO control)
            await self.gpio.set_light(machine_id, color, blink=True)

            # Also activate siren for critical
            if severity == "CRITICAL":
                await self.gpio.set_siren(machine_id, True)

            return True

        except Exception as e:
            logger.error(f"Failed to activate Andon light: {e}")
            return False


class EmailChannel(NotificationChannel):
    """Send email via SendGrid"""

    def __init__(self, sendgrid_api_key: str, from_email: str):
        self.sendgrid_api_key = sendgrid_api_key
        self.from_email = from_email
        self.sendgrid_url = "https://api.sendgrid.com/v3/mail/send"

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Send email notification"""
        try:
            headers = {
                "Authorization": f"Bearer {self.sendgrid_api_key}",
                "Content-Type": "application/json"
            }

            # HTML email template
            html_content = f"""
            <html>
            <body style="font-family: Arial, sans-serif;">
                <div style="background: {'#f44336' if alert['severity'] == 'CRITICAL' else '#FF9800' if alert['severity'] == 'WARN' else '#2196F3'}; color: white; padding: 20px; border-radius: 8px 8px 0 0;">
                    <h2 style="margin: 0;">{alert['severity']}: {alert['title']}</h2>
                </div>
                <div style="background: #f5f5f5; padding: 20px; border-radius: 0 0 8px 8px;">
                    <p><strong>Description:</strong> {alert['description']}</p>
                    <p><strong>Machine:</strong> {alert['machine_id']}</p>
                    <p><strong>Lot:</strong> {alert.get('lot_id', 'N/A')}</p>
                    <p><strong>Time:</strong> {alert['created_at']}</p>
                    <a href="https://platform.example.com/alerts/{alert['id']}"
                       style="background: #0f3460; color: white; padding: 10px 20px; text-decoration: none; border-radius: 4px; display: inline-block; margin-top: 10px;">
                        View Alert
                    </a>
                </div>
            </body>
            </html>
            """

            payload = {
                "personalizations": [{
                    "to": [{"email": recipient}],
                    "subject": f"[{alert['severity']}] {alert['title']}"
                }],
                "from": {"email": self.from_email},
                "content": [{
                    "type": "text/html",
                    "value": html_content
                }]
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(
                    self.sendgrid_url,
                    headers=headers,
                    json=payload,
                    timeout=5
                )

            return response.status_code == 202

        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False


class WebhookChannel(NotificationChannel):
    """Send webhook to external systems (ERP, CMMS)"""

    def __init__(self, webhook_urls: List[str], secret: str):
        self.webhook_urls = webhook_urls
        self.secret = secret

    async def send(self, alert: Dict, recipient: str) -> bool:
        """Send webhook notification"""
        try:
            payload = {
                "event": "alert.created",
                "timestamp": datetime.utcnow().isoformat(),
                "data": alert
            }

            # Add HMAC signature
            import hmac
            import hashlib
            signature = hmac.new(
                self.secret.encode(),
                str(payload).encode(),
                hashlib.sha256
            ).hexdigest()

            headers = {
                "Content-Type": "application/json",
                "X-Webhook-Signature": signature
            }

            success = True
            async with httpx.AsyncClient() as client:
                for url in self.webhook_urls:
                    try:
                        response = await client.post(
                            url,
                            headers=headers,
                            json=payload,
                            timeout=5
                        )
                        if response.status_code not in [200, 201, 202]:
                            logger.error(f"Webhook failed for {url}: {response.status_code}")
                            success = False
                    except Exception as e:
                        logger.error(f"Webhook error for {url}: {e}")
                        success = False

            return success

        except Exception as e:
            logger.error(f"Failed to send webhook: {e}")
            return False


class NotificationDispatcher:
    """Dispatches alerts to appropriate channels"""

    def __init__(self, config: Dict):
        self.config = config
        self.channels = self._init_channels()

    def _init_channels(self) -> Dict[str, NotificationChannel]:
        """Initialize all notification channels"""
        channels = {}

        # Operator screen (MQTT)
        channels["operator_screen"] = OperatorScreenChannel(self.config["mqtt_client"])

        # Supervisor push (FCM)
        channels["supervisor_push"] = SupervisorPushChannel(self.config["fcm_api_key"])

        # SMS (Twilio)
        channels["sms"] = SMSChannel(
            self.config["twilio_sid"],
            self.config["twilio_token"],
            self.config["twilio_from"]
        )

        # Andon light (GPIO)
        channels["andon"] = AndonLightChannel(self.config["gpio_controller"])

        # Email (SendGrid)
        channels["email"] = EmailChannel(
            self.config["sendgrid_api_key"],
            self.config["from_email"]
        )

        # Webhook
        channels["webhook"] = WebhookChannel(
            self.config["webhook_urls"],
            self.config["webhook_secret"]
        )

        return channels

    async def dispatch(self, alert: Dict, channels: List[str], recipients: Dict[str, str]):
        """
        Dispatch alert to specified channels
        channels: list of channel names
        recipients: dict mapping channel name to recipient identifier
        """
        tasks = []

        for channel_name in channels:
            if channel_name in self.channels:
                recipient = recipients.get(channel_name)
                if recipient:
                    tasks.append(
                        self._send_to_channel(self.channels[channel_name], alert, recipient)
                    )

        # Send to all channels concurrently
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Log results
        for channel_name, result in zip(channels, results):
            if isinstance(result, Exception):
                logger.error(f"Failed to send via {channel_name}: {result}")
            elif not result:
                logger.warning(f"Channel {channel_name} returned False")

        return all(results)

    async def _send_to_channel(self, channel: NotificationChannel, alert: Dict, recipient: str):
        """Send to single channel with error handling"""
        try:
            return await channel.send(alert, recipient)
        except Exception as e:
            logger.error(f"Channel send error: {e}")
            return False
```

## 4. Escalation Logic

```python
# backend/alert-service/app/escalation_service.py

from datetime import datetime, timedelta
from typing import Dict, List
import asyncio

class EscalationService:
    """Manages alert escalation timeline"""

    def __init__(self, db, notification_dispatcher):
        self.db = db
        self.dispatcher = notification_dispatcher
        self.escalation_rules = self._load_escalation_rules()

    def _load_escalation_rules(self) -> Dict:
        """Load escalation timelines"""
        return {
            "WARN": [
                {"delay": timedelta(minutes=5), "channels": ["sms"], "role": "shift_engineer"},
                {"delay": timedelta(minutes=15), "channels": ["call"], "role": "production_manager"},
                {"delay": timedelta(minutes=30), "channels": ["email_vp"], "role": "vp_operations"}
            ],
            "CRITICAL": [
                {"delay": timedelta(minutes=0), "channels": ["operator_screen", "supervisor_push", "andon"]},
                {"delay": timedelta(minutes=5), "channels": ["sms", "call"], "role": "shift_engineer"},
                {"delay": timedelta(minutes=15), "channels": ["call", "email"], "role": "production_manager"},
                {"delay": timedelta(minutes=30), "channels": ["email_vp", "cmms_ticket"], "role": "vp_operations"}
            ]
        }

    async def start_escalation(self, alert: Dict):
        """Start escalation timer for alert"""
        severity = alert["severity"]
        rules = self.escalation_rules.get(severity, [])

        for step in rules:
            # Schedule escalation step
            asyncio.create_task(
                self._schedule_escalation_step(alert, step)
            )

    async def _schedule_escalation_step(self, alert: Dict, step: Dict):
        """Schedule single escalation step"""
        await asyncio.sleep(step["delay"].total_seconds())

        # Check if alert still unacknowledged
        current_alert = await self.db.get_alert(alert["id"])

        if current_alert["status"] == "open":
            logger.info(f"Escalating alert {alert['id']} after {step['delay']}")

            # Get recipients for role
            recipients = await self._get_recipients_for_role(step["role"])

            # Send notifications
            await self.dispatcher.dispatch(alert, step["channels"], recipients)

            # Update escalation level
            await self.db.update_escalation_level(alert["id"], current_alert["escalation_level"] + 1)

    async def _get_recipients_for_role(self, role: str) -> Dict[str, str]:
        """Get contact information for role"""
        # Query database for users with role
        users = await self.db.get_users_by_role(role)

        recipients = {}
        for user in users:
            if "sms" in user["notification_channels"]:
                recipients["sms"] = user["phone"]
            if "call" in user["notification_channels"]:
                recipients["call"] = user["phone"]
            if "email" in user["notification_channels"]:
                recipients["email"] = user["email"]
            if "push" in user["notification_channels"]:
                recipients["supervisor_push"] = user["fcm_token"]

        return recipients

    async def cancel_escalation(self, alert_id: str):
        """Cancel escalation when alert is acknowledged"""
        # Mark alert as acknowledged
        await self.db.acknowledge_alert(alert_id)

        # Stop any pending escalation timers
        # (In production, use task cancellation or Redis keys)
        logger.info(f"Escalation cancelled for alert {alert_id}")
```

## 5. Alert Dashboard UI

```javascript
// frontend/supervisor-dashboard/alerts.js

class AlertManager {
    constructor() {
        this.alerts = [];
        this.filter = {
            status: 'open',
            severity: null,
            machine: null
        };
    }

    async loadAlerts() {
        const params = new URLSearchParams({
            status: this.filter.status,
            limit: 50
        });

        if (this.filter.severity) {
            params.append('severity', this.filter.severity);
        }

        const response = await fetch(`/v1/alerts?${params}`);
        const data = await response.json();
        this.alerts = data.alerts;
        this.render();
    }

    render() {
        const container = document.getElementById('alertsList');
        container.innerHTML = '';

        // Group by severity
        const critical = this.alerts.filter(a => a.severity === 'CRITICAL');
        const warnings = this.alerts.filter(a => a.severity === 'WARN');
        const info = this.alerts.filter(a => a.severity === 'INFO');

        // Render critical first
        [...critical, ...warnings, ...info].forEach(alert => {
            const item = this.createAlertElement(alert);
            container.appendChild(item);
        });

        // Update badge counts
        this.updateBadgeCounts();
    }

    createAlertElement(alert) {
        const div = document.createElement('div');
        div.className = `alert-item ${alert.severity}`;
        div.innerHTML = `
            <div class="alert-header">
                <span class="alert-code">${alert.code}</span>
                <span class="alert-time">${this.timeAgo(alert.created_at)}</span>
            </div>
            <div class="alert-message">${alert.title}</div>
            <div class="alert-description">${alert.description}</div>
            <div class="alert-machine">📍 ${alert.machine_code} - ${alert.dept_code}</div>
            <div class="alert-meta">
                <span>Lot: ${alert.lot_code || 'N/A'}</span>
                <span>Escalation: Level ${alert.escalation_level}</span>
            </div>
            ${alert.status === 'open' ? `
                <div class="alert-actions">
                    <button class="alert-ack" onclick="alertManager.acknowledge('${alert.id}')">
                        ✓ ACKNOWLEDGE
                    </button>
                    <button class="alert-resolve" onclick="alertManager.resolve('${alert.id}')">
                        ✓ RESOLVE
                    </button>
                </div>
            ` : ''}
        `;
        return div;
    }

    async acknowledge(alertId) {
        const notes = prompt('Enter acknowledgment notes:');
        if (!notes) return;

        const response = await fetch(`/v1/alerts/${alertId}/ack`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ notes })
        });

        if (response.ok) {
            console.log('Alert acknowledged');
            this.loadAlerts();
        }
    }

    async resolve(alertId) {
        const resolution = prompt('Enter resolution details:');
        if (!resolution) return;

        const response = await fetch(`/v1/alerts/${alertId}/resolve`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ resolution })
        });

        if (response.ok) {
            console.log('Alert resolved');
            this.loadAlerts();
        }
    }

    timeAgo(timestamp) {
        const seconds = Math.floor((new Date() - new Date(timestamp)) / 1000);
        const intervals = {
            'year': 31536000,
            'month': 2592000,
            'week': 604800,
            'day': 86400,
            'hour': 3600,
            'minute': 60
        };

        for (const [unit, secondsInUnit] of Object.entries(intervals)) {
            const interval = Math.floor(seconds / secondsInUnit);
            if (interval >= 1) {
                return `${interval} ${unit}${interval > 1 ? 's' : ''} ago`;
            }
        }
        return 'Just now';
    }

    updateBadgeCounts() {
        const critical = this.alerts.filter(a => a.severity === 'CRITICAL' && a.status === 'open').length;
        const warnings = this.alerts.filter(a => a.severity === 'WARN' && a.status === 'open').length;

        document.querySelector('.alert-count-critical').textContent = critical;
        document.querySelector('.alert-count-warning').textContent = warnings;
    }
}

const alertManager = new AlertManager();
```

## 6. Alert Testing

```python
# tests/test_alert_rules.py

import pytest
from datetime import datetime, timedelta
from alert_service.rule_engine import RuleEngine

@pytest.fixture
def rule_engine():
    return RuleEngine(mock_db, mock_redis)

@pytest.mark.asyncio
async def test_cv_high_triggered(rule_engine):
    """Test CV_HIGH rule triggers when CV% exceeds limit"""
    sample = {
        "lot_id": "LOT-001",
        "machine_id": "CARD-07",
        "weight_g": 38.5
    }

    # Mock database to return CV% > limit
    mock_db.get_lot_quality.return_value = {"cv_pct": 1.2}
    mock_db.get_department_cv_limit.return_value = 1.0

    alerts = await rule_engine.evaluate(sample)

    assert len(alerts) == 1
    assert alerts[0]["rule_id"] == "CV_HIGH"
    assert alerts[0]["severity"] == "WARN"

@pytest.mark.asyncio
async def test_cv_critical_triggered(rule_engine):
    """Test CV_CRIT rule triggers on 3 consecutive failures"""
    sample = {
        "lot_id": "LOT-003",
        "machine_id": "CARD-07"
    }

    # Mock 3 consecutive failures
    mock_db.get_recent_lots.return_value = [
        {"verdict": "FAIL"},
        {"verdict": "FAIL"},
        {"verdict": "FAIL"}
    ]

    alerts = await rule_engine.evaluate(sample)

    assert len(alerts) == 1
    assert alerts[0]["rule_id"] == "CV_CRIT"
    assert alerts[0]["severity"] == "CRITICAL"

@pytest.mark.asyncio
async def test_scale_offline_triggered(rule_engine):
    """Test SCALE_OFFLINE rule triggers after 10 min"""
    sample = {
        "machine_id": "CARD-09"
    }

    # Mock last sample 15 minutes ago
    last_sample_time = datetime.utcnow() - timedelta(minutes=15)
    mock_db.get_last_sample.return_value = {"ts": last_sample_time}

    alerts = await rule_engine.evaluate(sample)

    assert len(alerts) == 1
    assert alerts[0]["rule_id"] == "SCALE_OFFLINE"

@pytest.mark.asyncio
async def test_deduplication(rule_engine):
    """Test that same alert is not sent twice within window"""
    sample = {
        "lot_id": "LOT-001",
        "machine_id": "CARD-07"
    }

    # First evaluation
    alerts1 = await rule_engine.evaluate(sample)
    assert len(alerts1) == 1

    # Second evaluation immediately after (should be deduplicated)
    alerts2 = await rule_engine.evaluate