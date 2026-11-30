USE `life_mind_health`;

-- 情绪日记：一天一篇，由定时任务调 agent 内部接口生成后落库
CREATE TABLE IF NOT EXISTS `emotion_diary` (
    `id`            BIGINT        NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id`       BIGINT        NOT NULL COMMENT '归属用户ID',
    `record_date`   DATE          NOT NULL COMMENT '日记归属日期',
    `mood`          VARCHAR(32)            DEFAULT NULL COMMENT '主导情绪：开心/平静/焦虑/低落/生气/疲惫',
    `intensity`     TINYINT       NOT NULL DEFAULT 0 COMMENT '情绪强度 0-3，0-无明显情绪',
    `score`         TINYINT                DEFAULT NULL COMMENT '心情打分 1-5',
    `tags`          VARCHAR(256)           DEFAULT NULL COMMENT '触发因素标签，逗号分隔',
    `title`         VARCHAR(128)           DEFAULT NULL COMMENT '日记标题',
    `content`       TEXT                   DEFAULT NULL COMMENT '日记正文',
    `source_quote`  VARCHAR(512)           DEFAULT NULL COMMENT '触发判断的用户原话',
    `message_count` INT           NOT NULL DEFAULT 0 COMMENT '参与生成的 user 消息条数',
    `degraded`      TINYINT       NOT NULL DEFAULT 0 COMMENT '是否降级生成：0-否 1-是',
    `create_time`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `deleted`       TINYINT       NOT NULL DEFAULT 0 COMMENT '逻辑删除：0-否 1-是',
    PRIMARY KEY (`id`),
    -- 逻辑删除下唯一键要带上 deleted，否则删掉旧日记后同一天再也插不进新的
    UNIQUE KEY `uk_user_date` (`user_id`, `record_date`, `deleted`),
    KEY `idx_user_date` (`user_id`, `record_date`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COMMENT = '情绪日记表';
