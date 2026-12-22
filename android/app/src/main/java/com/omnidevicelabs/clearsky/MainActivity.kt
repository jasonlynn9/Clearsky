package com.omnidevicelabs.clearsky

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.webkit.JavascriptInterface
import android.content.res.Configuration
import androidx.core.view.WindowCompat
import java.util.Locale
import android.webkit.GeolocationPermissions
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

/**
 * Clearsky is the same web app as the PWA. It opens the last page saved from the GitHub Pages
 * site and quietly downloads any newer one for next launch, so pushed updates arrive without
 * reinstalling. With nothing saved yet it uses the copy bundled inside the APK.
 * Files in app/src/main/assets are served from a private https address so that
 * the page behaves like a normal website (storage, fetch to Open-Meteo and the NWS).
 * Weather data is fetched directly from the phone. No server, no tunnel.
 */
class MainActivity : Activity() {

    private lateinit var web: WebView
    private var geoCallback: GeolocationPermissions.Callback? = null
    private var geoOrigin: String? = null
    private var tts: TextToSpeech? = null
    private var insetTop = 0f
    private var insetBottom = 0f

    companion object {
        const val HOST = "appassets.androidplatform.net"
        const val START = "https://$HOST/index.html"
        const val REQ_LOCATION = 7
        const val SITE = "https://jasonlynn9.github.io/Clearsky/"
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = FrameLayout(this)
        root.setBackgroundColor(Color.parseColor("#151c28"))
        WindowCompat.setDecorFitsSystemWindows(window, false)
        window.statusBarColor = Color.TRANSPARENT
        window.navigationBarColor = Color.TRANSPARENT
        // Status bar sits on the sky-colored header, so its icons stay light.
        WindowCompat.getInsetsController(window, window.decorView).isAppearanceLightStatusBars = false
        web = WebView(this)
        root.addView(web, FrameLayout.LayoutParams(-1, -1))
        setContentView(root)

        // Draw edge to edge: the sky header runs up behind the status bar and the page scrolls
        // behind the gesture bar. The page gets the bar sizes as CSS variables (--sat, --sab).
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, 0, bars.right, ime.bottom)
            val d = resources.displayMetrics.density
            insetTop = bars.top / d; insetBottom = (if (ime.bottom > 0) 0 else bars.bottom) / d
            pushInsets()
            WindowInsetsCompat.CONSUMED
        }
        tts = TextToSpeech(this) { ok -> if (ok == TextToSpeech.SUCCESS) tts?.language = Locale.US }

        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            setGeolocationEnabled(true)
            userAgentString = "$userAgentString Clearsky/${BuildConfig.VERSION_NAME} (personal weather app)"
        }
        WebView.setWebContentsDebuggingEnabled(true)
        web.addJavascriptInterface(Bridge(), "ClearskyNative")

        web.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, req: WebResourceRequest): WebResourceResponse? {
                val u = req.url
                if (u.host != HOST) return null
                val path = (u.path ?: "/index.html").trimStart('/').ifEmpty { "index.html" }
                if (path == "index.html") return WebResourceResponse("text/html", "utf-8", latestPage())
                return try {
                    val mime = when {
                        path.endsWith(".html") -> "text/html"
                        path.endsWith(".js") -> "text/javascript"
                        path.endsWith(".json") || path.endsWith(".webmanifest") -> "application/json"
                        path.endsWith(".png") -> "image/png"
                        path.endsWith(".css") -> "text/css"
                        else -> "application/octet-stream"
                    }
                    WebResourceResponse(mime, "utf-8", assets.open(path))
                } catch (e: Exception) {
                    WebResourceResponse("text/plain", "utf-8", 404, "Not found", mapOf(), "".byteInputStream())
                }
            }

            override fun onPageFinished(view: WebView, url: String) = pushInsets()

            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                // Source links (Open-Meteo, NWS) open in the phone's browser.
                if (req.url.host == HOST) return false
                startActivity(Intent(Intent.ACTION_VIEW, req.url))
                return true
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
                if (checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
                    callback.invoke(origin, true, false)
                } else {
                    geoOrigin = origin; geoCallback = callback
                    requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION), REQ_LOCATION)
                }
            }
        }

        if (savedInstanceState != null) web.restoreState(savedInstanceState) else web.loadUrl(START)
    }

    /** App page, never waiting on the network. Each page carries a build stamp
     *  (<!-- clearsky-build:N --> on its second line). Show whichever is newer: the copy last
     *  downloaded for this channel, or the copy bundled in the APK. So a fresh Run from Android
     *  Studio shows exactly what was installed until the site has something newer. A newer site
     *  copy is fetched in the background for next launch. */
    /** "stable" (main branch, the site root) or "beta" (beta branch, /beta/). Chosen in the app's Settings. */
    private fun channel(): String = getSharedPreferences("clearsky", MODE_PRIVATE).getString("channel", "stable") ?: "stable"
    private fun remoteUrl(ch: String) = if (ch == "beta") SITE + "beta/index.html" else SITE + "index.html"
    private fun savedFile(ch: String) = java.io.File(filesDir, if (ch == "beta") "remote-index-beta.html" else "remote-index.html")

    private fun buildOf(b: ByteArray): Long =
        Regex("clearsky-build:(\\d+)").find(String(b, 0, minOf(b.size, 4000), Charsets.UTF_8))?.groupValues?.get(1)?.toLongOrNull() ?: 0L

    private fun latestPage(): java.io.InputStream {
        val ch = channel()
        val saved = savedFile(ch)
        val bundled = assets.open("index.html").use { it.readBytes() }
        val mine = if (saved.length() > 100_000) saved.readBytes() else null
        Thread { download(saved, ch) }.start()
        return if (mine != null && buildOf(mine) >= buildOf(bundled)) mine.inputStream() else bundled.inputStream()
    }

    private fun download(saved: java.io.File, ch: String): ByteArray? = try {
        val c = java.net.URL(remoteUrl(ch)).openConnection() as java.net.HttpURLConnection
        c.connectTimeout = 4000; c.readTimeout = 8000; c.useCaches = false
        c.setRequestProperty("Cache-Control", "no-cache")
        if (c.responseCode != 200) null else {
            val bytes = c.inputStream.use { it.readBytes() }
            val text = String(bytes, Charsets.UTF_8)
            if (bytes.size > 100_000 && text.contains("Clearsky") && text.trimEnd().endsWith("</html>")) {
                val tmp = java.io.File(filesDir, "remote-index-$ch.tmp")
                tmp.writeBytes(bytes); tmp.renameTo(saved)
                bytes
            } else null
        }
    } catch (_: Exception) { null }

    private fun pushInsets() {
        if (!::web.isInitialized) return
        web.evaluateJavascript("document.documentElement.style.setProperty('--sat','${insetTop}px');document.documentElement.style.setProperty('--sab','${insetBottom}px');document.documentElement.classList.add('app')", null)
    }

    /** Small bridge for things a web page can't do inside a WebView. */
    inner class Bridge {
        @JavascriptInterface fun speak(text: String) { tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "say") }
        @JavascriptInterface fun canSpeak(): Boolean = tts != null
        @JavascriptInterface fun getChannel(): String = channel()
        /** Switch update channel: fetch that channel's page now (so the switch is immediate), then reload. */
        @JavascriptInterface fun setChannel(ch: String) {
            val c = if (ch == "beta") "beta" else "stable"
            getSharedPreferences("clearsky", MODE_PRIVATE).edit().putString("channel", c).apply()
            Thread {
                download(savedFile(c), c)
                runOnUiThread { web.loadUrl(START) }
            }.start()
        }
        @JavascriptInterface fun setBarColor(hex: String) {
            runOnUiThread { try { findViewById<FrameLayout>(android.R.id.content).getChildAt(0)?.setBackgroundColor(Color.parseColor(hex)) } catch (_: Exception) {} }
        }
    }

    override fun onDestroy() { tts?.shutdown(); super.onDestroy() }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, results: IntArray) {
        if (code == REQ_LOCATION) {
            val ok = results.any { it == PackageManager.PERMISSION_GRANTED }
            geoCallback?.invoke(geoOrigin, ok, false)
            geoCallback = null
        }
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        web.saveState(out)
    }

    // The app uses #hash pages, so the system Back gesture walks back through them.
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else super.onBackPressed()
    }
}
