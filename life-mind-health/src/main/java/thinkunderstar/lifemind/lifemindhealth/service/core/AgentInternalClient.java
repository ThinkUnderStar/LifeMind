package thinkunderstar.lifemind.lifemindhealth.service.core;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestTemplate;
import thinkunderstar.lifemind.lifemindhealth.dto.response.AgentResult;
import thinkunderstar.lifemind.lifemindhealth.dto.response.EmotionGenerateResult;
import thinkunderstar.lifemind.lifemindhealth.exception.BusinessException;

import java.time.LocalDate;
import java.util.Map;

/**
 * agent 内部接口客户端。
 *
 * <p>只走内网直连（不经网关）：网关的 JWT 过滤器会覆盖身份头，而这里用的是
 * 共享密钥 {@code X-Internal-Token}，不是用户 JWT。
 *
 * <p>共享密钥与 agent 侧 {@code INTERNAL_API_TOKEN} 是同一个值，
 * 两边都放在各自 Nacos 配置里；agent 那边缺失即 401，本服务缺失时不发请求直接报错。
 */
@Slf4j
@Component
public class AgentInternalClient {

    private final RestTemplate restTemplate;

    private final ObjectMapper objectMapper;

    /**
     * agent 内部接口根地址，如 http://127.0.0.1:8004/life-mind/agent/v1/internal
     */
    @Value("${life-mind.health.agent.internal-url:http://127.0.0.1:8004/life-mind/agent/v1/internal}")
    private String agentInternalUrl;

    /**
     * 与 agent 的 INTERNAL_API_TOKEN 同值
     */
    @Value("${life-mind.health.agent.internal-token:}")
    private String internalToken;

    /**
     * 调用超时由 RestTemplate 的工厂 bean 统一配置，见 HealthConfig。
     */
    public AgentInternalClient(RestTemplate restTemplate, ObjectMapper objectMapper) {
        this.restTemplate = restTemplate;
        this.objectMapper = objectMapper;
    }

    /**
     * 请求 agent 生成指定用户某一天的情绪日记。
     *
     * @return 生成结果；agent 返回业务失败或网络异常时抛 BusinessException，
     *         由定时任务捕获后跳过该用户，不影响其他用户
     */
    public EmotionGenerateResult generateEmotionDiary(Long userId, LocalDate date) {
        if (internalToken == null || internalToken.isBlank()) {
            throw new BusinessException(500, "未配置 agent 内部共享密钥");
        }

        String url = agentInternalUrl + "/emotion-diary/generate";
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        headers.set("X-Internal-Token", internalToken);
        headers.set("LifeMind-Client", "health");

        Map<String, Object> body = Map.of(
                "user_id", userId,
                "date", date.toString()
        );

        try {
            ResponseEntity<String> response = restTemplate.postForEntity(
                    url, new HttpEntity<>(body, headers), String.class);
            AgentResult<EmotionGenerateResult> result = objectMapper.readValue(
                    response.getBody(), new TypeReference<AgentResult<EmotionGenerateResult>>() {
                    });
            if (!result.isSuccess() || result.getData() == null) {
                throw new BusinessException(500, "agent 生成情绪日记失败：" + result.getMessage());
            }
            return result.getData();
        } catch (BusinessException e) {
            throw e;
        } catch (Exception e) {
            log.error("调用 agent 情绪生成接口失败: userId={} date={}", userId, date, e);
            throw new BusinessException(500, "调用 agent 情绪生成接口失败");
        }
    }
}
