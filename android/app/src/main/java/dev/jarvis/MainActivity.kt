package dev.jarvis

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_AUTOSTART = "autostart"
    }

    private lateinit var status: TextView
    private lateinit var toggle: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        status = findViewById(R.id.status)
        toggle = findViewById(R.id.toggle)

        toggle.setOnClickListener {
            if (JarvisService.running) {
                stopService(Intent(this, JarvisService::class.java))
            } else if (hasPermissions()) {
                ContextCompat.startForegroundService(this, Intent(this, JarvisService::class.java))
            } else {
                requestPermissions(requiredPermissions(), 1)
            }
            toggle.postDelayed(::refresh, 300)
        }

        if (intent.getBooleanExtra(EXTRA_AUTOSTART, false) && !JarvisService.running && hasPermissions()) {
            ContextCompat.startForegroundService(this, Intent(this, JarvisService::class.java))
            moveTaskToBack(true)
        }
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, perms, results)
        if (hasPermissions()) {
            ContextCompat.startForegroundService(this, Intent(this, JarvisService::class.java))
            toggle.postDelayed(::refresh, 300)
        } else {
            status.text = "Microphone permission is required"
        }
    }

    private fun refresh() {
        status.text = if (JarvisService.running) "Listening for \"Nova\"" else "Nova is off"
        toggle.text = if (JarvisService.running) "Stop Nova" else "Start Nova"
    }

    private fun requiredPermissions(): Array<String> =
        if (Build.VERSION.SDK_INT >= 33)
            arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
        else arrayOf(Manifest.permission.RECORD_AUDIO)

    private fun hasPermissions() = requiredPermissions().all {
        ContextCompat.checkSelfPermission(this, it) == PackageManager.PERMISSION_GRANTED
    }
}
