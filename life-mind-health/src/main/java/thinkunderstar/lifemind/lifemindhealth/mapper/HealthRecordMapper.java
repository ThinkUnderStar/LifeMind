package thinkunderstar.lifemind.lifemindhealth.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import thinkunderstar.lifemind.lifemindhealth.entity.HealthRecord;

/**
 * 身体状况记录 Mapper。
 *
 * <p>基础 CRUD 走 BaseMapper，条件查询在 service 层用 LambdaQueryWrapper 拼，
 * 单表场景不需要写 XML。
 */
public interface HealthRecordMapper extends BaseMapper<HealthRecord> {
}
