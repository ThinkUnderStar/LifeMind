-- 插件能力描述表：给 agent 组装系统提示词用（不是插件市场文案）。
--
-- 为什么单独一张表而不是在 plugin 上加两列：
--   1. plugin 表是「市场目录」，管上下架与默认启用，跟着运营走；
--      这张表是「给模型看的说明书」，跟着工具能力走。两者的改动节奏不同，
--      混在一起改一次就要动一次市场表。
--   2. 一张插件可能先上架、后补说明书（比如工具还没做完时），
--      这张表没行就等于「不给模型任何承诺」，是安全的默认值。
--
-- 与 plugin 的关系：plugin_key 一对一，展示名仍取 plugin.name，不在这里再存一份，
-- 避免同一件事写两处、改名时漏改一边。

CREATE TABLE IF NOT EXISTS `plugin_prompt` (
  `id` bigint NOT NULL AUTO_INCREMENT COMMENT '主键',
  `plugin_key` varchar(50) NOT NULL COMMENT '插件标识：与 plugin.plugin_key、agent 工具名前缀一致',
  `summary` varchar(255) NOT NULL COMMENT '一句话能力概述，拼进提示词首行',
  `capabilities` text NOT NULL COMMENT '能力清单，一行一条（- 开头），按行渲染成列表；不写工具名，写用户能听懂的人话',
  `status` tinyint NOT NULL DEFAULT '1' COMMENT '是否启用到提示词：0-停用 1-启用；停用不影响插件本身',
  `sort` int NOT NULL DEFAULT '0' COMMENT '排序，越小越靠前',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_plugin_key` (`plugin_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='插件能力描述：供 agent 组装系统提示词的插件板块';

-- 日程与待办（plugin_key = schedule，agent 侧 21 个 schedule_* 工具）。
-- 文案口径：写「用户能办成什么事」，不写工具名。工具名对模型没用，还会诱导它报出内部标识。
INSERT INTO `plugin_prompt` (`plugin_key`, `summary`, `capabilities`, `status`, `sort`)
VALUES (
  'schedule',
  '记事情、查安排、管重复计划、写备忘',
  '- 新建日程或待办，带开始时间、截止时间、地点、备注、提前提醒\n- 修改、完成、取消、删除条目，也支持一次处理多条\n- 查某一天或某段时间的安排、某条事项的详情、今天和本周的完成情况、未来几天要触发的提醒\n- 建重复计划（每周三、每天八点这类），可改整个系列或从某次起往后改，也可停掉\n- 记备忘：没有明确时间点、也不用打勾的随手记，可改、可删、可查',
  1,
  10
);
