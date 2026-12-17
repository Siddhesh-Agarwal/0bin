[% extends "base.tpl" %]
[% block content %]
<form class="compose" method="post" action="/paste/create" @submit.prevent="encryptAndSendPaste()">
  <div class="progress" v-show="isLoading">
    <div class="progress-bar" role="progressbar" aria-label="Saving paste"></div>
  </div>

  <textarea rows="10" class="textarea" id="content" name="content" autofocus
    aria-label="Paste content" @keydown.ctrl.enter="encryptAndSendPaste()"></textarea>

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
      <label class="button upload-file" v-if="support.fileUpload" :class="{ disabled: isUploading }">
        {% isUploading ? 'Uploading...' : 'Upload file' %}
        <input type="file" class="visually-hidden" id="file-upload" @change="handleUpload($event.target.files)">
      </label>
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
[% endblock %]
