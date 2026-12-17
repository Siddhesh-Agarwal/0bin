<!DOCTYPE html>
<html lang="en">

<head>
  <meta charset="utf-8">
  <title>0bin - encrypted pastebin</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="0bin is a client-side-encrypted alternative pastebin. You can store code/text/images online for a set period of time and share with the world. Featuring burn after reading, history, clipboard.">

  <link rel="icon" href="/static/img/favicon.ico" />
  <link rel="apple-touch-icon" href="/static/img/apple-touch-icon.png" />

  [% if not settings.DEBUG %]
  <link href="/static/css/style.min.css?{{ VERSION }}" rel="stylesheet" />
  [% else %]
  <link href="/static/css/style.css?{{ VERSION }}" rel="stylesheet" />
  [% endif %]
</head>

<body>

  <div id="app" :class="{ 'reader-mode': readerMode }">

    <header class="site-header" @mouseleave="openPreviousPastesMenu = false">
      <a class="brand" href="/"><span>ø</span>bin</a>

      <nav class="site-nav">
        <ul>
          <li v-if="readerMode">
            <button type="button" class="link-button" title="Decrease font size" @click.prevent="decreaseFontSize()">A-</button>
          </li>
          <li v-if="readerMode">
            <button type="button" class="link-button" title="Increase font size" @click.prevent="increaseFontSize()">A+</button>
          </li>
          <li v-if="currentPaste.type === 'text'">
            <button type="button" class="link-button reader-toggle" @click.prevent="toggleReaderMode()">{% readerMode ? 'Code view' : 'Reader' %}</button>
          </li>
          <li class="submenu" v-if="previousPastes.length">
            <button type="button" class="link-button" @click.prevent="openPreviousPastesMenu = !openPreviousPastesMenu">Previous pastes</button>
            <ul class="previous-pastes" id="topmenu" v-if="openPreviousPastesMenu">
              <li v-for="paste in previousPastes" :class="{ active: paste.isCurrent }">
                <a :href="paste.link" @click="forceLoad(paste.link)">{% paste.displayDate %}</a>
              </li>
            </ul>
          </li>
        </ul>
      </nav>
    </header>

    <noscript class="noscript">
      <p>This pastebin uses client-side encryption, so JavaScript must be enabled.</p>
    </noscript>

    <div class="container">
      [% if paste is defined and paste.title %]
      <h1>{{ paste.title }}</h1>
      [% endif %]

      <div :class="['notice', 'notice-' + msg.type]" v-for="msg in messages">
        <button type="button" class="notice-close" aria-label="Dismiss"
          @click.prevent="$event.target.parentNode.remove()">×</button>
        <strong class="notice-title" v-if="msg.title" v-html="msg.title"></strong>
        <span class="notice-body" v-html="msg.content"></span>
        <a v-if="msg.action.message" href="#" @click.once.prevent="msg.action.callback($event)">{% msg.action.message %}</a>
      </div>

      <main id="main">[% block content %][% endblock %]</main>
    </div>

    <footer class="site-footer">
      <ul>
        [% for entry in settings.MENU %]
        <li>
          [% if "mailto:" in entry[1] %]
          <span :title='formatEmail(`{{ entry[1].replace("mailto:", "").replace("@", "__AT__") }}`)' class="email-link">
            {{ entry[0] }}
          </span>
          [% else %]
          <a href="{{ entry[1] }}">{{ entry[0] }}</a>
          [% endif %]
        </li>
        [% endfor %]
      </ul>

      [% if settings.DISPLAY_COUNTER %]
      <span class="paste-count"><strong>{{ pastes_count }}</strong> pastes øbinned</span>
      [% endif %]
    </footer>

  </div>

  [% if not settings.DEBUG %]
  <script src="/static/js/main.min.js?{{ VERSION }}"></script>
  [% else %]
  <script src="/static/js/vue.js"></script>
  <script src="/static/js/sjcl.js"></script>
  <script src="/static/js/behavior.js?{{ VERSION }}"></script>
  <script src="/static/js/prettify.min.js"></script>
  [% endif %]

  <script type="text/javascript">
    zerobin.max_size = {{ settings.MAX_SIZE }};
  </script>

</body>

</html>
