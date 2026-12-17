[% extends "base.tpl" %]
[% block content %]
[% if "burn_after_reading" in (paste.expiration|string) %]
[% if keep_alive %]
<div class="notice notice-primary">
  <button type="button" class="notice-close" aria-label="Dismiss"
    @click.prevent="$event.target.parentNode.remove()">×</button>
  <strong class="notice-title">Ok</strong>
  <span class="notice-body">This paste will be deleted the next time it is read.</span>
</div>
[% else %]
<div class="notice notice-warning">
  <button type="button" class="notice-close" aria-label="Dismiss"
    @click.prevent="$event.target.parentNode.remove()">×</button>
  <strong class="notice-title">Warning</strong>
  <span class="notice-body">This paste has self-destructed. If you close this window, there is no way to recover it.</span>
</div>
[% endif %]
[% endif %]

<div class="paste">
  <form class="paste-form" action="/" method="get" accept-charset="utf-8">
    <div class="progress" v-show="isLoading">
      <div class="progress-bar" role="progressbar" aria-label="Decrypting paste"></div>
    </div>

    <div class="paste-head">
      [% set expiration = paste.humanized_expiration %]
      [% if expiration %]
      <span id="expiration-tag">Expire {{ expiration }}</span>
      [% else %]
      <span></span>
      [% endif %]

      <div class="paste-actions">
        <button v-if="support.clipboard && currentPaste.type === 'text'" @click.prevent="copyToClipboard()"
          type="button" id="clip-button" class="button">Copy</button>

        <a class="button download-link" :href="currentPaste.downloadLink.url"
          :download="currentPaste.downloadLink.name">Download</a>

        <button class="button btn-clone" type="button" @click.prevent="handleClone()">Clone</button>

        <a class="button" href="/">New paste</a>

        <button class="button danger" type="button" v-if="currentPaste.ownerKey"
          @click.prevent="handleDeletePaste()">Delete</button>
      </div>
    </div>

    <pre id="paste-content" class="prettyprint" v-if="!readerMode"><code>{{ paste.content }}</code></pre>

    <div id="readable-paste-content" v-if="readerMode">{% currentPaste.content %}</div>

    [% if paste.btc_tip_address %]
    <details class="options tip">
      <summary>Tip</summary>
      <div class="tip-row">
        <a class="btc-tip-address" href="bitcoin:{{ paste.btc_tip_address }}">{{ paste.btc_tip_address }}</a>
        <button v-if="support.clipboard" type="button" class="button"
          @click.prevent="copyBTCAdressToClipboard()">{% btcCopied ? 'Copied' : 'Copy' %}</button>
      </div>
    </details>
    [% endif %]
  </form>
</div>

<!-- For cloning -->
<div class="submit-form clone">
  <form class="compose" method="post" action="/paste/create" @submit.prevent="encryptAndSendPaste()">
    <div class="progress" v-show="isLoading">
      <div class="progress-bar" role="progressbar" aria-label="Saving paste"></div>
    </div>

    <textarea rows="10" class="textarea" id="content" name="content" aria-label="Paste content"
      @keydown.ctrl.enter="encryptAndSendPaste()"></textarea>

    <details class="options">
      <summary>Options (not encrypted)</summary>
      <div class="fields">
        <label class="field">
          <span class="field-label">Title</span>
          <input type="text" class="input paste-excerpt" name="paste-excerpt"
            placeholder="Visible to anyone, including search engines" v-model="newPaste.title" maxlength="60">
        </label>

        <label class="field">
          <span class="field-label">BTC tip address</span>
          <input type="text" class="input paste-btc-tip-address" name="paste-btc-tip-address"
            placeholder="Leave empty to use the default address" v-model="newPaste.btcTipAddress" maxlength="50">
        </label>
      </div>
    </details>

    <div class="toolbar">
      <div class="toolbar-group">
        <button type="button" class="button" @click.prevent="handleCancelClone()">Cancel</button>
      </div>

      <div class="toolbar-group">
        <select id="expiration" name="expiration" class="select" aria-label="Expiration" v-model="newPaste.expiration">
          <option value="burn_after_reading">Burn after reading</option>
          <option selected value="1_day">Expire in 1 day</option>
          <option value="1_month">Expire in 1 month</option>
          <option value="never">Never expire</option>
        </select>
        <button type="submit" class="button primary">Paste</button>
      </div>
    </div>
  </form>
</div>
[% endblock %]
