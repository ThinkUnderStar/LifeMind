package thinkunderstar.lifemind.lifemindhealth.service.core.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.common.ResultCode;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordCreateRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.request.HealthRecordQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.HealthRecordResponse;
import thinkunderstar.lifemind.lifemindhealth.entity.HealthRecord;
import thinkunderstar.lifemind.lifemindhealth.exception.BusinessException;
import thinkunderstar.lifemind.lifemindhealth.mapper.HealthRecordMapper;
import thinkunderstar.lifemind.lifemindhealth.security.LifeMindUserDetails;
import thinkunderstar.lifemind.lifemindhealth.service.core.HealthRecordService;
import thinkunderstar.lifemind.lifemindhealth.util.UserContext;

import java.time.LocalDate;
import java.util.Objects;

/**
 * 身体状况记录服务实现。
 */
@Slf4j
@Service
public class HealthRecordServiceImpl implements HealthRecordService {

    /**
     * 单页上限：防止一次拉全表
     */
    private static final int MAX_PAGE_SIZE = 100;

    private final HealthRecordMapper recordMapper;

    public HealthRecordServiceImpl(HealthRecordMapper recordMapper) {
        this.recordMapper = recordMapper;
    }

    @Override
    public Result<HealthRecordResponse> create(HealthRecordCreateRequest request) {
        // userId 的来源分两种：agent 用内部 token 调用时会显式带；前端走网关时留空，
        // 一律以身份头为准，绝不信任前端自报的 userId——否则谁都能往别人名下写数据
        Long userId = resolveUserId(request.getUserId());

        HealthRecord record = new HealthRecord();
        record.setUserId(userId);
        record.setRecordDate(request.getRecordDate() == null ? LocalDate.now() : request.getRecordDate());
        record.setMetric(request.getMetric());
        record.setMetricName(request.getMetricName() == null ? request.getMetric() : request.getMetricName());
        record.setValue(request.getValue());
        record.setUnit(request.getUnit());
        record.setSourceQuote(request.getSourceQuote());
        record.setNote(request.getNote());
        record.setSource(request.getSource() == null ? UserContext.currentClient() : request.getSource());

        recordMapper.insert(record);
        log.info("身体状况记录已写入: userId={} metric={} source={}", userId, record.getMetric(), record.getSource());
        return Result.success(BeanUtil.copyProperties(record, HealthRecordResponse.class));
    }

    @Override
    public Result<IPage<HealthRecordResponse>> page(HealthRecordQueryRequest queryRequest) {
        Long userId = UserContext.currentUserId();
        int size = queryRequest.getSize() == null || queryRequest.getSize() <= 0
                ? 50 : Math.min(queryRequest.getSize(), MAX_PAGE_SIZE);

        LambdaQueryWrapper<HealthRecord> wrapper = new LambdaQueryWrapper<HealthRecord>()
                .eq(HealthRecord::getUserId, userId)
                .eq(queryRequest.getMetric() != null && !queryRequest.getMetric().isBlank(),
                        HealthRecord::getMetric, queryRequest.getMetric())
                .ge(queryRequest.getStartDate() != null, HealthRecord::getRecordDate, queryRequest.getStartDate())
                .le(queryRequest.getEndDate() != null, HealthRecord::getRecordDate, queryRequest.getEndDate())
                .orderByDesc(HealthRecord::getRecordDate)
                .orderByDesc(HealthRecord::getCreateTime);

        IPage<HealthRecord> raw = recordMapper.selectPage(new Page<>(1, size), wrapper);
        IPage<HealthRecordResponse> result = new Page<>(raw.getCurrent(), raw.getSize(), raw.getTotal());
        result.setRecords(raw.getRecords().stream()
                .map(r -> BeanUtil.copyProperties(r, HealthRecordResponse.class))
                .toList());
        return Result.success(result);
    }

    @Override
    public Result<Void> delete(Long id) {
        Long userId = UserContext.currentUserId();
        HealthRecord existing = recordMapper.selectById(id);
        if (existing == null || !Objects.equals(existing.getUserId(), userId)) {
            throw new BusinessException(ResultCode.NOT_FOUND, "记录不存在");
        }
        recordMapper.deleteById(id);
        return Result.success();
    }

    /**
     * agent 代写走内部 token，没有网关注入的身份头，用请求体里的 userId；
     * 前端请求一律用身份头，忽略请求体里的值。
     */
    private Long resolveUserId(Long bodyUserId) {
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        boolean hasHeaderUser = auth != null && auth.getPrincipal() instanceof LifeMindUserDetails;
        if (hasHeaderUser) {
            return UserContext.currentUserId();
        }
        if (bodyUserId == null) {
            throw new BusinessException(ResultCode.UNAUTHORIZED, "缺少用户身份");
        }
        return bodyUserId;
    }
}
