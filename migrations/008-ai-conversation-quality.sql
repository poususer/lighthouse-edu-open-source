CREATE TABLE IF NOT EXISTS ai_answer_feedback (
  id BIGINT NOT NULL AUTO_INCREMENT,
  session_id VARCHAR(64) NOT NULL,
  actor_user_id BIGINT NULL,
  channel VARCHAR(16) NOT NULL,
  rating TINYINT NOT NULL,
  comment VARCHAR(1000) NULL,
  question TEXT NULL,
  answer TEXT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'open',
  resolution_note VARCHAR(1000) NULL,
  create_time DATETIME NOT NULL,
  update_time DATETIME NOT NULL,
  PRIMARY KEY (id),
  KEY idx_ai_feedback_session_time (session_id, create_time),
  KEY idx_ai_feedback_queue (status, rating, create_time),
  KEY idx_ai_feedback_channel_time (channel, create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS ai_action_metric (
  id BIGINT NOT NULL AUTO_INCREMENT,
  event VARCHAR(16) NOT NULL,
  action VARCHAR(64) NOT NULL,
  actor_user_id BIGINT NOT NULL,
  outcome VARCHAR(16) NOT NULL,
  duration_ms INT NOT NULL,
  error_code VARCHAR(64) NULL,
  create_time DATETIME NOT NULL,
  PRIMARY KEY (id),
  KEY idx_ai_action_metric_time (event, create_time),
  KEY idx_ai_action_metric_action_time (action, create_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
