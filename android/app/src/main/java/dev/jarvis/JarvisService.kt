package dev.jarvis

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import org.vosk.android.SpeechService
import org.vosk.android.StorageService
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/**
 * Loop: wake word -> speech-to-text -> brain -> text-to-speech -> wake word.
 * If the reply ends with a question, it listens again without the wake word,
 * so you can answer "Shall I?" directly.
 */
class JarvisService : Service() {

    companion object {
        @Volatile var running = false
        private const val TAG = "Jarvis"
        private const val CHANNEL = "jarvis"
        private const val IDLE_RESET_MS = 5 * 60 * 1000L
        private const val CONVERSATION_WINDOW_MS = 10_000L
    }

    private val main = Handler(Looper.getMainLooper())
    private var voskModel: Model? = null
    private var wakeListener: SpeechService? = null
    private var recognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = null
    private val beep = ToneGenerator(AudioManager.STREAM_MUSIC, 80)
    @Volatile private var lastInteraction = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        running = true
        startInForeground()

        tts = TextToSpeech(this) { status ->
            if (status != TextToSpeech.SUCCESS) Log.e(TAG, "TTS init failed: $status")
        }
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) {}
            override fun onDone(id: String?) {
                main.post { if (id == "reply_end") startWakeWord() else startConversationWindow() }
            }
            @Deprecated("Deprecated in Java")
            override fun onError(id: String?) {
                main.post { startWakeWord() }
            }
        })

        // Copies the bundled model out of assets on first run, then starts listening.
        StorageService.unpack(this, "model-en-us", "model",
            { model -> voskModel = model; startWakeWord() },
            { e -> Log.e(TAG, "Vosk model failed to load", e); updateNotification("Wake word model missing") })
        main.post(healthCheck)
    }

    override fun onDestroy() {
        running = false
        main.removeCallbacksAndMessages(null)
        stopWakeWord()
        voskModel?.close()
        recognizer?.destroy()
        tts?.shutdown()
        beep.release()
        super.onDestroy()
    }

    // ---------- brain health ----------
    @Volatile private var brainOnline = true

    private val healthCheck = object : Runnable {
        override fun run() {
            thread {
                val ok = runCatching {
                    val conn = URL(BuildConfig.BRAIN_URL + "/health").openConnection() as HttpURLConnection
                    conn.connectTimeout = 3_000
                    conn.readTimeout = 3_000
                    conn.responseCode == 200
                }.getOrDefault(false)
                if (ok != brainOnline) {
                    brainOnline = ok
                    // Only touch the notification while idle, so we don't overwrite "Thinking…".
                    main.post { if (wakeListener != null) updateNotification(idleText()) }
                }
            }
            main.postDelayed(this, 60_000)
        }
    }

    private fun idleText() =
        if (brainOnline) "Listening for \"Nova\"" else "Brain offline: open Termux and start it"

    // ---------- wake word ----------
    private fun startWakeWord() {
        updateNotification(idleText())
        val model = voskModel ?: return
        stopWakeWord()
        // Restricting the grammar to one word makes Vosk a cheap, offline wake-word spotter.
        val recognizer = Recognizer(model, 16000f, "[\"nova\", \"[unk]\"]")
        wakeListener = SpeechService(recognizer, 16000f).also {
            it.startListening(object : org.vosk.android.RecognitionListener {
                override fun onPartialResult(hypothesis: String?) = check(hypothesis, "partial")
                override fun onResult(hypothesis: String?) = check(hypothesis, "text")
                override fun onFinalResult(hypothesis: String?) {}
                override fun onError(e: Exception?) { Log.e(TAG, "Vosk error", e) }
                override fun onTimeout() {}
            })
        }
    }

    private fun check(hypothesis: String?, field: String) {
        val heard = hypothesis?.let { JSONObject(it).optString(field) } ?: return
        if (heard.isNotBlank() && field == "text") Log.d(TAG, "Vosk heard: $heard")
        if ("nova" in heard) {
            Log.i(TAG, "Wake word heard: $heard")
            main.post { onWakeWord() }
        }
    }

    private fun stopWakeWord() {
        wakeListener?.let { it.stop(); it.shutdown() }
        wakeListener = null
    }

    private fun onWakeWord() {
        if (wakeListener == null) return  // already triggered
        stopWakeWord()
        beep.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        main.postDelayed({ listen() }, 250)
    }

    // ---------- speech to text ----------
    // After each reply, keep listening for CONVERSATION_WINDOW_MS without needing the wake word.
    // Google's recognizer gives up after ~5s of silence, so we restart it until the window ends.
    private var conversationUntil = 0L
    private var retriedDisconnect = false

    private fun startConversationWindow() {
        conversationUntil = System.currentTimeMillis() + CONVERSATION_WINDOW_MS
        beep.startTone(ToneGenerator.TONE_PROP_ACK, 80)
        main.postDelayed({ listen() }, 150)
    }

    private fun inConversation() = System.currentTimeMillis() < conversationUntil

    private fun listenAgainOrSleep() {
        if (inConversation()) listen() else { conversationUntil = 0; startWakeWord() }
    }

    private val listenTimeout = Runnable {
        Log.w(TAG, "No speech result in 15s, giving up")
        recognizer?.cancel()
        startWakeWord()
    }

    private fun listen() {
        Log.i(TAG, "Starting speech recognizer")
        updateNotification("Listening…")
        main.removeCallbacks(listenTimeout)
        main.postDelayed(listenTimeout, 15_000)
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        }
        // A fresh recognizer every time: Android kills Google's speech service after a few
        // hours idle, and an old SpeechRecognizer then fails instantly with error 11.
        recognizer?.destroy()
        recognizer = SpeechRecognizer.createSpeechRecognizer(this).apply {
            setRecognitionListener(listener)
            startListening(intent)
        }
    }

    private val listener = object : RecognitionListener {
        override fun onResults(results: Bundle?) {
            main.removeCallbacks(listenTimeout)
            retriedDisconnect = false
            val text = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
            Log.i(TAG, "Heard: \"$text\"")
            if (text.isNullOrBlank()) listenAgainOrSleep() else askBrain(text)
        }
        override fun onError(error: Int) {
            main.removeCallbacks(listenTimeout)
            Log.w(TAG, "Recognizer error $error")
            if (error == SpeechRecognizer.ERROR_SERVER_DISCONNECTED && !retriedDisconnect) {
                retriedDisconnect = true  // service restarting: one immediate retry
                main.postDelayed({ listen() }, 300)
                return
            }
            retriedDisconnect = false
            if (error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT || error == SpeechRecognizer.ERROR_NO_MATCH) listenAgainOrSleep() else startWakeWord()
        }
        override fun onReadyForSpeech(params: Bundle?) { Log.i(TAG, "Recognizer ready") }
        override fun onBeginningOfSpeech() { Log.i(TAG, "Speech started") }
        override fun onRmsChanged(rmsdB: Float) {}
        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEndOfSpeech() { Log.i(TAG, "Speech ended") }
        override fun onPartialResults(partialResults: Bundle?) {}
        override fun onEvent(eventType: Int, params: Bundle?) {}
    }

    // ---------- brain ----------
    private fun askBrain(text: String) {
        updateNotification("Thinking: $text")
        thread {
            var listenAfter = true
            val reply = try {
                if (lastInteraction > 0 && System.currentTimeMillis() - lastInteraction > IDLE_RESET_MS) {
                    post("/reset", JSONObject())  // a fresh conversation keeps each call cheap
                }
                val res = post("/ask", JSONObject().put("text", text))
                // The brain says listen=false after starting music, so we don't transcribe the song.
                listenAfter = res.optBoolean("listen", true)
                res.getString("reply")
            } catch (e: Exception) {
                Log.e(TAG, "Brain unreachable", e)
                "I can't reach my brain. Is the Termux server running?"
            }
            Log.i(TAG, "Brain replied (listen=$listenAfter): $reply")
            lastInteraction = System.currentTimeMillis()
            main.post { speak(reply, listenAfter) }
        }
    }

    private fun post(path: String, body: JSONObject): JSONObject {
        val conn = URL(BuildConfig.BRAIN_URL + path).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 3_000
        conn.readTimeout = 120_000  // learning a new skill can take a while
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        conn.outputStream.use { it.write(body.toString().toByteArray()) }
        return conn.inputStream.bufferedReader().use { JSONObject(it.readText()) }
    }

    // ---------- text to speech ----------
    private fun speak(text: String, listenAfter: Boolean = true) {
        updateNotification(text)
        tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, if (listenAfter) "reply" else "reply_end")
    }

    // ---------- notification ----------
    private fun startInForeground() {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "Nova", NotificationManager.IMPORTANCE_LOW)
        )
        ServiceCompat.startForeground(
            this, 1, notification("Starting…"), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        )
    }

    private fun updateNotification(text: String) {
        getSystemService(NotificationManager::class.java).notify(1, notification(text))
    }

    private fun notification(text: String): Notification =
        NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("Nova")
            .setContentText(text)
            .setOngoing(true)
            .build()
}
