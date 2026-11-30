package thinkunderstar.lifemind.lifemindhealth.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import thinkunderstar.lifemind.lifemindhealth.entity.EmotionDiary;

/**
 * 情绪日记 Mapper。
 *
 * <p>基础 CRUD 走 BaseMapper。一天一篇的唯一约束由数据库
 * {@code uk_user_date(user_id, record_date)} 保证，「今天是否已生成」在 service 层用
 * LambdaQueryWrapper 查，并发重跑交给唯一索引兜底。
 */
public interface EmotionDiaryMapper extends BaseMapper<EmotionDiary> {
}
