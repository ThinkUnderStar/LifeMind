USE `life_mind_bill`;

-- 待确认账单：先声明「会有这笔钱进出但还没付」。
-- pending 态可随意改，金额/方向/日期的 1 天锁定窗口从转正那刻才开始算。
-- 转正写 status=confirmed + confirmed_bill_id，放弃写 status=cancelled（保留记录，从预演移除）。
--
-- source_ref_id / source_period 只给订阅自动生成的行用：
-- 前者是订阅ID，后者是「这一期本该哪天扣」。两者 + user_id 上的唯一索引负责幂等——
-- 定时任务重复跑、服务重启后补跑，都不会给同一期生成两条待确认。
-- 手动记的待确认这两列是 NULL，MySQL 唯一索引允许多个 NULL，互不冲突。
CREATE TABLE IF NOT EXISTS `pending_bill` (
    `id`                BIGINT          NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id`           BIGINT          NOT NULL COMMENT '归属用户ID',
    `direction`         VARCHAR(16)     NOT NULL COMMENT '方向：expense-出账 income-入账',
    `amount`            DECIMAL(14, 2)  NOT NULL COMMENT '金额（必填，正数）',
    `expected_date`     DATE            NOT NULL COMMENT '预计发生日期：现金流预演排期用',
    `purpose`           VARCHAR(128)            DEFAULT NULL COMMENT '用途：非必填，允许后补',
    `note`              VARCHAR(512)            DEFAULT NULL COMMENT '备注',
    `status`            VARCHAR(16)     NOT NULL DEFAULT 'pending' COMMENT '状态：pending/confirmed/cancelled',
    `confirmed_bill_id` BIGINT                   DEFAULT NULL COMMENT '转正后关联的正式账单ID',
    `source`            VARCHAR(32)     NOT NULL DEFAULT 'web' COMMENT '来源：web/agent/subscription_sentinel',
    `source_ref_id`     BIGINT                   DEFAULT NULL COMMENT '订阅扣款来源的订阅ID；手动记为 NULL',
    `source_period`     DATE                     DEFAULT NULL COMMENT '订阅扣款的应扣日（这一期），幂等键的一部分',
    `create_time`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_time`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    `deleted`           TINYINT         NOT NULL DEFAULT 0 COMMENT '逻辑删除：0-否 1-是',
    PRIMARY KEY (`id`),
    KEY `idx_user_status_date` (`user_id`, `status`, `expected_date`),
    UNIQUE KEY `uk_source_period` (`user_id`, `source_ref_id`, `source_period`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COMMENT = '待确认账单表';
