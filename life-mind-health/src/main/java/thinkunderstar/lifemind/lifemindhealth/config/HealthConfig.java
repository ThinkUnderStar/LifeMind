package thinkunderstar.lifemind.lifemindhealth.config;

import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.client.RestTemplate;

import java.time.Duration;

/**
 * 健康服务专用 bean 配置。
 *
 * <p>RestTemplate 必须显式设超时：默认无限等待，agent 那头模型推理卡顿时
 * 定时任务会一直挂着，后续用户再也生成不了日记。
 */
@Configuration
public class HealthConfig {

    @Bean
    public RestTemplate healthRestTemplate(RestTemplateBuilder builder) {
        return builder
                .setConnectTimeout(Duration.ofSeconds(3))
                .setReadTimeout(Duration.ofSeconds(60))
                .build();
    }
}
