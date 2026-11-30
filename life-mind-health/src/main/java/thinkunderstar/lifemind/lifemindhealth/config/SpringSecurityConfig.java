package thinkunderstar.lifemind.lifemindhealth.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import thinkunderstar.lifemind.lifemindhealth.filter.HeaderAuthenticationFilter;
import thinkunderstar.lifemind.lifemindhealth.filter.InternalTokenFilter;

/**
 * 安全配置。
 *
 * <p>本服务不做登录，也不发令牌：认证在网关完成，这里只负责
 * 「把网关注入的请求头还原成已登录身份」并把所有接口都要求为已认证。
 *
 * <p>与 schedule 一致：没有公开接口，只放行 {@code /error}，防止错误转发被二次拦成 401。
 */
@Configuration
@EnableWebSecurity
public class SpringSecurityConfig {

    @Bean
    public SecurityFilterChain securityFilterChain(
            HttpSecurity http,
            HeaderAuthenticationFilter headerAuthenticationFilter,
            InternalTokenFilter internalTokenFilter
    ) throws Exception {
        // 两个过滤器都在 Spring Security 链里跑：内部 token 的先执行，
        // 它自己只管 /internal/** 并放行其余路径；身份恢复的随后处理网关流量
        http.addFilterBefore(internalTokenFilter, UsernamePasswordAuthenticationFilter.class);
        http.addFilterBefore(headerAuthenticationFilter, UsernamePasswordAuthenticationFilter.class);

        http.formLogin(form -> form.disable());
        http.logout(logout -> logout.disable());
        http.httpBasic(basic -> basic.disable());

        http.authorizeHttpRequests(auth -> auth
                // /internal/** 的鉴权由 InternalTokenFilter 用共享密钥做，
                // 这里放行以免 anyRequest().authenticated() 把它拦成 401
                .requestMatchers("/error", "/internal/**").permitAll()
                .anyRequest().authenticated()
        );

        http.sessionManagement(session -> session.disable());
        http.csrf(csrf -> csrf.disable());

        return http.build();
    }
}
