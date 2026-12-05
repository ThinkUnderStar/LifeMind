-- ============================================================================
-- 模块② 订阅哨兵：盯周期扣款与试用到期
--
-- 设计要点：
-- 1. next_charge_date 是哨兵的核心——扫描时按它算「还有几天扣款」，
--    到扣款日当天由 SubscriptionChargeService 生成待确认账（不自动记账）；
-- 2. trial_end_date 非空表示这是一笔试用订阅，到期前提醒「即将扣费」，
--    试用期内即使到了 next_charge_date 也不生成扣款；
-- 3. cycle 只影响「下次扣款日」的滚动推进，金额按每期存，不做年化折算。
--
-- 已删除的两列：last_amount（涨价检测）、last_used_date（闲置检测）。
-- 它们要求系统自己推断「上次扣多少」「多久没用」，用户没设过也不认，误报成本高于收益。
-- ============================================================================
CREATE TABLE IF NOT EXISTS `subscription` (
  `id`               BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
  `user_id`          BIGINT       NOT NULL COMMENT '归属用户',
  `name`             VARCHAR(100) NOT NULL COMMENT '订阅名称，如 Netflix / iCloud',
  `amount`           DECIMAL(12,2) NOT NULL COMMENT '当前每期金额',
  `currency`         VARCHAR(8)   NOT NULL DEFAULT 'CNY' COMMENT '币种',
  `cycle`            VARCHAR(20)  NOT NULL COMMENT '周期：weekly/monthly/quarterly/yearly',
  `next_charge_date` DATE         NOT NULL COMMENT '下次扣款日',
  `trial_end_date`   DATE         DEFAULT NULL COMMENT '试用到期日，非空表示当前是试用期',
  `category`         VARCHAR(50)  DEFAULT NULL COMMENT '分类：影音/云存储/软件/会员…',
  `status`           VARCHAR(20)  NOT NULL DEFAULT 'active' COMMENT '状态：active/cancelled/expired',
  `source`           VARCHAR(30)  NOT NULL DEFAULT 'manual' COMMENT '来源：manual/bill_detected',
  `note`             VARCHAR(500) DEFAULT NULL COMMENT '备注',
  `create_time`      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time`      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  `deleted`          TINYINT      NOT NULL DEFAULT 0 COMMENT '逻辑删除：0正常 1已删',
  PRIMARY KEY (`id`),
  KEY `idx_user_status` (`user_id`, `status`),
  KEY `idx_next_charge` (`next_charge_date`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci COMMENT = '订阅哨兵：周期订阅与试用管理';
