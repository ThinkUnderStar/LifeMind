USE `life_mind_health`;

-- 身体状况记录：一行一条指标，agent 在聊天里识别到数据后静默写入
CREATE TABLE IF NOT EXISTS `health_record` (
    `id`           BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id`      BIGINT       NOT NULL COMMENT '归属用户ID',
    `record_date`  DATE         NOT NULL COMMENT '指标归属日期',
    `metric`       VARCHAR(64)  NOT NULL COMMENT '指标名：weight/blood_pressure/heart_rate/sleep/blood_sugar/step',
    `metric_name`  VARCHAR(64)           DEFAULT NULL COMMENT '指标展示名',
    `value`        VARCHAR(128) NOT NULL COMMENT '指标值：数值或文本（如 120/80）',
    `unit`         VARCHAR(32)           DEFAULT NULL COMMENT '单位：kg/mmHg/bpm/h/mmol/L/步',
    `source_quote` VARCHAR(512)          DEFAULT NULL COMMENT '用户原话：这条指标从哪句话抽出',
    `note`         VARCHAR(512)          DEFAULT NULL COMMENT '备注',
    `source`       VARCHAR(16)  NOT NULL DEFAULT 'web' COMMENT '来源：web-手填 agent-聊天静默记录',
    `create_time`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `deleted`      TINYINT      NOT NULL DEFAULT 0 COMMENT '逻辑删除：0-否 1-是',
    PRIMARY KEY (`id`),
    KEY `idx_user_date` (`user_id`, `record_date`),
    KEY `idx_user_metric_date` (`user_id`, `metric`, `record_date`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COMMENT = '身体状况记录表';
