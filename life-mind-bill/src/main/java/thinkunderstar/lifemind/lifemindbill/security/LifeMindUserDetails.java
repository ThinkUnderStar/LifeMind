package thinkunderstar.lifemind.lifemindbill.security;

import lombok.Data;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

import java.util.Collection;

/**
 * 下游服务的用户身份载体：与 account / message / schedule / health 一致。
 * 认证在网关完成，这里只把网关注入的头还原成「已登录」用户。
 */
@Data
public class LifeMindUserDetails implements UserDetails {

    private String username;
    private String password;

    /** 用户ID：网关注入，业务层的唯一归属依据 */
    private Long userId;

    /** 调用方标识：web-前端手填 agent-智能体代操作 */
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
