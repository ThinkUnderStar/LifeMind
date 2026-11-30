package thinkunderstar.lifemind.lifemindhealth.security;

import lombok.Data;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

import java.util.Collection;

/**
 * 下游服务的用户身份载体。
 *
 * <p>字段与 account / message / schedule 服务一致：认证在网关完成，这里只是把
 * {@code LifeMind-User-*} 请求头还原成一个「已登录」的用户对象，
 * 业务层要用户 ID 时从 SecurityContext 取，不接受前端自报。
 */
@Data
public class LifeMindUserDetails implements UserDetails {

    private String username;

    private String password;

    /**
     * 用户ID：网关注入，业务层的唯一归属依据
     */
    private Long userId;

    /**
     * 调用方标识：web-前端手写 agent-智能体代操作。
     *
     * <p>健康服务的身体状况记录几乎都来自 agent 静默写入，靠这个字段区分来源。
     */
    private String client;

    private Collection<? extends GrantedAuthority> authorities;

    @Override
    public Collection<? extends GrantedAuthority> getAuthorities() {
        return this.authorities;
    }

    @Override
    public String getPassword() {
        return this.password;
    }

    @Override
    public String getUsername() {
        return this.username;
    }

    @Override
    public boolean isAccountNonExpired() {
        return true;
    }

    @Override
    public boolean isAccountNonLocked() {
        return true;
    }

    @Override
    public boolean isCredentialsNonExpired() {
        return true;
    }

    @Override
    public boolean isEnabled() {
        return true;
    }
}
