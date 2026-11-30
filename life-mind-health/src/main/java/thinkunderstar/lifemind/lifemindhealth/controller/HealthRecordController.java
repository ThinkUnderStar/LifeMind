package thinkunderstar.lifemind.lifemindhealth.controller;

import com.baomidou.mybatisplus.core.metadata.IPage;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordCreateRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.HealthRecordResponse;
import thinkunderstar.lifemind.lifemindhealth.service.core.HealthRecordService;

/**
 * 身体状况记录接口。
 *
 * <p>读取走前端（网关身份头）；写入主要由 agent 调 {@code /internal/record} 完成，
 * 这里保留一个面向用户的 create 供手填。
 */
@RestController
@RequestMapping("/record")
public class HealthRecordController {

    private final HealthRecordService recordService;

    public HealthRecordController(HealthRecordService recordService) {
        this.recordService = recordService;
    }

    /**
     * 用户手填一条记录。
     */
    @PostMapping("/create")
    public Result<HealthRecordResponse> create(@Valid @RequestBody HealthRecordCreateRequest request) {
        return recordService.create(request);
    }

    /**
     * 分页查询当前用户的记录。
     */
    @GetMapping("/page")
    public Result<IPage<HealthRecordResponse>> page(@ModelAttribute HealthRecordQueryRequest queryRequest) {
        return recordService.page(queryRequest);
    }

    /**
     * 删除一条记录（逻辑删除，仅限本人）。
     */
    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable("id") Long id) {
        return recordService.delete(id);
    }
}
