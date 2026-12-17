[% extends "base.tpl" %]
[% block content %]
<div class="admin">
  <div class="page-head">
    <h2>Admin Panel</h2>
    <form action="./logout/" method="post">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <button type="submit" class="button">Logout</button>
    </form>
  </div>

  [% if status == "error" %]
  <div class="notice notice-danger" role="alert">{{message}}</div>
  [% endif %]
  [% if status == "ok" and message %]
  <div class="notice notice-success" role="alert">{{message}}</div>
  [% endif %]

  <form action="." method="post" class="admin-form">
    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
    <label class="field">
      <span class="field-label">Paste URL or ID</span>
      <input name="paste" type="text" class="input" placeholder="Paste URL or ID here">
    </label>
    <button type="submit" class="button danger">Delete</button>
  </form>
</div>
[% endblock %]
