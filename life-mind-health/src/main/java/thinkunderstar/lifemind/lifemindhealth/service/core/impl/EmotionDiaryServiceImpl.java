package thinkunderstar.lifemind.lifemindhealth.service.core.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import thinkunderstar.lifemind.lifemindhealth.common.Result;
import thinkunderstar.lifemind.lifemindhealth.dto.request.EmotionDiaryQueryRequest;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionDiaryResponse;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionGenerateResult;
import thinkunderstar.lifemind.lifemindhealth.entity.EmotionDiary;
import thinkunderstar.lifemind.lifemindhealth.entity.HealthRecord;
import thinkunderstar.lifemind.lifemindhealth.exception.BusinessException;
import thinkunderstar.lifemind.lifemindhealth.mapper.EmotionDiaryMapper;
import thinkunderstar.lifemind.lifemindhealth.mapper.HealthRecordMapper;
import thinkunderstar.lifemind.lifemindhealth.service.core.AgentInternalClient;
import thinkunderstar.lifemind.lifemindhealth.service.core.EmotionDiaryService;
import thinkunderstar.lifemind.lifemindhealth.util.UserContext;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/**
 * 情绪日记服务实现。
 *
 * <p>生成链路刻意不写进 agent 的主对话图：agent 那边只提供一个无副作用的内部接口
 * （读会话、出 JSON、不落库、不进长期记忆），本服务负责把结果落库。
 * 这样定时任务的重跑、失败重试都只影响健康服务自己的表。
 */
@Slf4j
@Service
public class EmotionDiaryServiceImpl implements EmotionDiaryService {

    private static final int MAX_PAGE_SIZE = 60;

    private final EmotionDiaryMapper diaryMapper;

    private final HealthRecordMapper recordMapper;

    private final AgentInternalClient agentInternalClient;

    public EmotionDiaryServiceImpl(EmotionDiaryMapper diaryMapper,
                                   HealthRecordMapper recordMapper,
                                   AgentInternalClient agentInternalClient) {
        this.diaryMapper = diaryMapper;
        this.recordMapper = recordMapper;
        this.agentInternalClient = agentInternalClient;
    }

    @Override
    public EmotionDiaryResponse generateForUser(Long userId, LocalDate date) {
        // 先问 agent 要结果。它那边只做读取和生成，不落库、不进记忆，失败可安全重试
        EmotionGenerateResult generated = agentInternalClient.generateEmotionDiary(userId, date);

        // 平静的一天不写日记：强度不足时 agent 会返回 should_write=false，
        // 此时没有标题正文，写进去只会是一堆空壳记录
        if (!Boolean.TRUE.equals(generated.getShouldWrite())) {
            log.info("当天无需写日记: userId={} date={} intensity={}",
                    userId, date, generated.getIntensity());
            return null;
        }

        EmotionDiary diary = new EmotionDiary();
        diary.setUserId(userId);
        diary.setRecordDate(date);
        diary.setMood(generated.getMood());
        diary.setIntensity(generated.getIntensity() == null ? 0 : generated.getIntensity());
        diary.setScore(generated.getScore());
        diary.setTags(generated.getTags() == null ? null : String.join(",", generated.getTags()));
        diary.setTitle(generated.getTitle());
        diary.setContent(generated.getContent());
        diary.setSourceQuote(generated.getSourceQuote());
        diary.setMessageCount(generated.getMessageCount() == null ? 0 : generated.getMessageCount());
        diary.setDegraded(Boolean.TRUE.equals(generated.getDegraded()) ? 1 : 0);

        // 一天一篇：先按 user_id + record_date 找，存在就更新，避免重跑插出第二篇
        EmotionDiary existing = diaryMapper.selectOne(new LambdaQueryWrapper<EmotionDiary>()
                .eq(EmotionDiary::getUserId, userId)
                .eq(EmotionDiary::getRecordDate, date)
                .last("limit 1"));
        if (existing == null) {
            diaryMapper.insert(diary);
        } else {
            diary.setId(existing.getId());
            diaryMapper.updateById(diary);
        }
        log.info("情绪日记已保存: userId={} date={} mood={}", userId, date, diary.getMood());
        EmotionDiaryResponse response = BeanUtil.copyProperties(diary, EmotionDiaryResponse.class);
        response.setDegraded(diary.getDegraded() != null && diary.getDegraded() == 1);
        return response;
    }

    @Override
    public List<Long> generateForActiveUsers(LocalDate date) {
        // 「活跃用户」的口径：当天在本服务写过健康记录的用户。
        // 不跨服务查会话表——健康服务只认自己的数据，避免和 agent 库耦合。
        List<Long> userIds = queryActiveUserIds(date);

        List<Long> succeeded = new ArrayList<>();
        for (Long userId : userIds) {
            // 已经生成过的跳过，支持任务重跑而不重复调 agent
            Long count = diaryMapper.selectCount(new LambdaQueryWrapper<EmotionDiary>()
                    .eq(EmotionDiary::getUserId, userId)
                    .eq(EmotionDiary::getRecordDate, date));
            if (count != null && count > 0) {
                continue;
            }
            try {
                generateForUser(userId, date);
                succeeded.add(userId);
            } catch (Exception e) {
                // 单个用户失败不能拖垮整批：记日志后继续下一个
                log.error("情绪日记生成失败，跳过该用户: userId={} date={}", userId, date, e);
            }
        }
        return succeeded;
    }

    /**
     * 查当天有健康记录的用户ID（去重）。
     */
    private List<Long> queryActiveUserIds(LocalDate date) {
        return recordMapper.selectList(
                        new LambdaQueryWrapper<HealthRecord>()
                                .select(HealthRecord::getUserId)
                                .eq(HealthRecord::getRecordDate, date)
                                .groupBy(HealthRecord::getUserId))
                .stream()
                .map(HealthRecord::getUserId)
                .filter(Objects::nonNull)
                .distinct()
                .toList();
    }

    @Override
    public Result<IPage<EmotionDiaryResponse>> page(EmotionDiaryQueryRequest queryRequest) {
        Long userId = UserContext.currentUserId();
        int size = queryRequest.getSize() == null || queryRequest.getSize() <= 0
                ? 30 : Math.min(queryRequest.getSize(), MAX_PAGE_SIZE);

        LambdaQueryWrapper<EmotionDiary> wrapper = new LambdaQueryWrapper<EmotionDiary>()
                .eq(EmotionDiary::getUserId, userId)
                .ge(queryRequest.getStartDate() != null, EmotionDiary::getRecordDate, queryRequest.getStartDate())
                .le(queryRequest.getEndDate() != null, EmotionDiary::getRecordDate, queryRequest.getEndDate())
                .orderByDesc(EmotionDiary::getRecordDate);

        IPage<EmotionDiary> raw = diaryMapper.selectPage(new Page<>(1, size), wrapper);
        IPage<EmotionDiaryResponse> result = new Page<>(raw.getCurrent(), raw.getSize(), raw.getTotal());
        result.setRecords(raw.getRecords().stream().map(d -> {
            EmotionDiaryResponse r = BeanUtil.copyProperties(d, EmotionDiaryResponse.class);
            r.setDegraded(d.getDegraded() != null && d.getDegraded() == 1);
            return r;
        }).toList());
        return Result.success(result);
    }

    @Override
    public Result<EmotionDiaryResponse> getByDate(LocalDate date) {
        Long userId = UserContext.currentUserId();
        EmotionDiary diary = diaryMapper.selectOne(new LambdaQueryWrapper<EmotionDiary>()
                .eq(EmotionDiary::getUserId, userId)
                .eq(EmotionDiary::getRecordDate, date)
                .last("limit 1"));
        if (diary == null) {
            throw new BusinessException(404, "当天尚未生成情绪日记");
        }
        EmotionDiaryResponse response = BeanUtil.copyProperties(diary, EmotionDiaryResponse.class);
        response.setDegraded(diary.getDegraded() != null && diary.getDegraded() == 1);
        return Result.success(response);
    }
}
