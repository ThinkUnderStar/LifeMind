package thinkunderstar.lifemind.lifemindbill;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * 账单服务入口。
 *
 * <p>本服务按「3 个功能模块 + 1 个后台通知」组织，每个模块一个子包：
 * <ol>
 *     <li>{@code module.bill}          — 模块① 账单：记一笔 / 查账 / 改账 / 红冲 / 统计 / 现金流预演；</li>
 *     <li>{@code module.subscription}  — 模块② 订阅哨兵：周期扣款、试用到期、闲置订阅、涨价；</li>
 *     <li>{@code module.pending}       — 模块③ 待确认账单：先声明「会有这笔钱进出但还没付」，到期确认后转正；</li>
 *     <li>{@code module.notification}  — 后台通知：余额不足预警，定时按现金流预演扫描并落库投递。</li>
 * </ol>
 *
 * <p>三个模块共享同一个账本域数据库（life_mind_bill），现金流预演要同时读正式账、
 * 待确认账和订阅扣款，因此共用一个服务而不拆成三个 JVM。对外仍按模块暴露独立接口。
 *
 * <p>@EnableScheduling 是余额预警定时任务的前提，不要删。
 */
@SpringBootApplication
@EnableScheduling
public class LifeMindBillApplication {

    public static void main(String[] args) {
        SpringApplication.run(LifeMindBillApplication.class, args);
    }

}
