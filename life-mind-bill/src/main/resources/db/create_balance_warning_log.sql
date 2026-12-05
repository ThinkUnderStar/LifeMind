-- ============================================================================
-- 后台通知：余额不足预警
--
-- 定时任务按现金流预演算出未来 N 天内会跌破安全线的日子，落库并投递通知。
-- 1. event_key = 日期 + 级别，配合 (user_id, event_key) 唯一键做去重——
--    同一天同一级别只提醒一次，用户改了账导致预演变化时旧预警不重复轰炸；
-- 2. notified 记录是否已成功投递，MQ 不可用时降级为只落库，下次扫描补发；
-- 3. level：1 预警（低于安全线），2 严重（预计余额为负）。
-- ============================================================================
CREATE TABLE IF NOT EXISTS `balance_warning_log` (
  `id`           BIGINT        NOT NULL AUTO_INCREMENT COMMENT '主键',
  `user_id`      BIGINT        NOT NULL COMMENT '归属用户',
  `warning_date` DATE          NOT NULL COMMENT '预计跌破安全线的日期',
  `balance`      DECIMAL(12,2) NOT NULL COMMENT '该日预计余额',
  `safety_line`  DECIMAL(12,2) NOT NULL COMMENT '安全线阈值',
  `level`        TINYINT       NOT NULL DEFAULT 1 COMMENT '级别：1预警 2严重（余额为负）',
  `message`      VARCHAR(500)  DEFAULT NULL COMMENT '预警文案',
  `notified`     TINYINT       NOT NULL DEFAULT 0 COMMENT '是否已投递通知：0未投 1已投',
  `event_key`    VARCHAR(100)  NOT NULL COMMENT '去重键：日期+级别',
  `create_time`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_event` (`user_id`, `event_key`),
  KEY `idx_user` (`user_id`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci COMMENT = '余额不足预警记录';
