package thinkunderstar.lifemind.lifemindhealth;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * 健康插件服务入口。
 *
 * <p>职责三条链路：
 * <ol>
 *     <li>身体状况记录：agent 在聊天里识别到体重/血压等数据后静默写入本服务；</li>
 *     <li>情绪日记：由本服务的定时任务调用 agent 的内部生成接口，产出当日日记并存库；</li>
 *     <li>健康提醒：agent 工具触发本服务，经 MQ 投递到 message 服务落库并弹窗。</li>
 * </ol>
 *
 * <p>{@code @EnableScheduling} 是情绪日记定时生成任务的前提，
 * 去掉后接口全部正常，但日记不会再自动生成。
 */
@SpringBootApplication
@EnableScheduling
public class LifeMindHealthApplication {

    public static void main(String[] args) {
        SpringApplication.run(LifeMindHealthApplication.class, args);
    }

}
