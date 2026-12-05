package thinkunderstar.lifemind.lifemindbill.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import thinkunderstar.lifemind.lifemindbill.filter.HeaderAuthenticationFilter;

/**
 * 安全配置：本服务不发令牌，只把网关注入的请求头还原成已登录身份。
 *
 * <p>本期没有 /internal/** 接口（agent 直连、共享密钥校验等链路后续经批准再接），
 * 因此只放行 /error，其余一律要求已认证。
 */
@Configuration
@EnableWebSecurity
public class SpringSecurityConfig {

    @Bean
    public SecurityFilterChain securityFilterChain(
            HttpSecurity http,
            HeaderAuthenticationFilter headerAuthenticationFilter
    ) throws Exception {
        http.addFilterBefore(headerAuthenticationFilter, UsernamePasswordAuthenticationFilter.class);

        http.formLogin(form -> form.disable());
        http.logout(logout -> logout.disable());
        http.httpBasic(basic -> basic.disable());

        http.authorizeHttpRequests(auth -> auth
                .requestMatchers("/error").permitAll()
                .anyRequest().authenticated()
        );

        http.sessionManagement(session -> session.disable());
        http.csrf(csrf -> csrf.disable());

        return http.build();
    }
}
