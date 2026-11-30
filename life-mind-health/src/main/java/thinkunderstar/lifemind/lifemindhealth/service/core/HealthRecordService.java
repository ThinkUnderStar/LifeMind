package thinkunderstar.lifemind.lifemindhealth.service.core;

import com.baomidou.mybatisplus.core.metadata.IPage;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordCreateRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.HealthRecordResponse;

/**
 * 身体状况记录服务。
 */
public interface HealthRecordService {

    /**
     * 写入一条指标记录（agent 静默写入或用户手填）。
     */
    Result<HealthRecordResponse> create(HealthRecordCreateRequest request);

    /**
     * 分页查询当前用户的记录。
     */
    Result<IPage<HealthRecordResponse>> page(HealthRecordQueryRequest queryRequest);

    /**
     * 删除一条记录（逻辑删除，仅限本人）。
     */
    Result<Void> delete(Long id);
}
