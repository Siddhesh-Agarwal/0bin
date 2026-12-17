[% extends "base.tpl" %]
[% block content %]
<div class="login-form">
  <h2>Admin Panel</h2>
  <form action="." method="post" class="admin-form">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    [% if status == "error" %]
    <div class="notice notice-danger" role="alert">{{message}}</div>
    [% endif %]
    <label class="field">
      <span class="field-label">Password</span>
      <input type="password" id="password-field" class="input" placeholder="Enter your admin password here"
        name="password">
    </label>
    <button type="submit" class="button primary">Login</button>
  </form>
</div>
[% endblock %]
