# ScoreSpotter Application Configuration
APP_VERSION = "1.0.0"
DATABASE_URL = "sqlite:///./judge_audit.db"  # Override with env var DATABASE_URL
SECRET_KEY = "change-me-in-production"        # Override with env var SECRET_KEY

# Allowed deviation per score range, highest range first: (key, label, lower bound of the final E-score
# (inclusive; None = no lower bound), default allowed deviation). A judge's score whose deviation from the
# final score is larger than the allowed deviation of the final score's range is flagged red. Users change
# the values on the Deviations page; they are stored in the database.
DEVIATION_BANDS = [
    ("9_8", "9.800–10.000", 9.8, 0.1),
    ("9_5", "9.500–9.775", 9.5, 0.2),
    ("9_0", "9.000–9.475", 9.0, 0.2),
    ("8_0", "8.000–8.975", 8.0, 0.3),
    ("below_8", "Below 8.000", None, 0.7),
]

# Anomaly defaults
DEFAULT_ANOMALY_REVIEW_Z = 2.5
DEFAULT_ANOMALY_STRONG_Z = 3.5
DEFAULT_MIN_SCORES_FOR_ANOMALY = 15

# Import defaults
PANEL_SIZE = 6              # E-judges per performance (E1 to E6)
REQUIRE_FULL_PANEL = True

# E-control scores: switched off for now. When False, E-control scores cannot be imported or used, and the
# E-control page shows a disabled toggle. Override with the environment variable CONTROL_ENABLED=true.
import os
CONTROL_ENABLED = os.getenv("CONTROL_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")

# Report traffic-light rules
CONCERN_RED_RATE = 0.10   # >10% red scores → Concern
REVIEW_AMBER_RATE = 0.20  # >20% amber scores → Review
MIN_OWN_COUNTRY_FOR_BIAS = 5

# Roles
ROLE_ADMIN = "admin"
ROLE_REVIEWER = "reviewer"
ROLE_VIEWER = "viewer"
