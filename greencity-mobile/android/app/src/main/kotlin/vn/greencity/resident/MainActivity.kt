package vn.greencity.resident

import android.Manifest
import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.VibrationAttributes
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.OpenableColumns
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.view.WindowManager
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.charset.StandardCharsets
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class MainActivity : FlutterActivity() {
    private val secureStorageChannel = "vn.greencity.resident/secure_storage"
    private val devicePlatformChannel = "vn.greencity.resident/device_platform"
    private val deepLinkEventsChannel = "vn.greencity.resident/deep_links"
    private val callAudioChannel = "vn.greencity.resident/call_audio"
    private val callAudioEventsChannel = "vn.greencity.resident/call_audio_events"
    private val keystoreAlias = "greencity_resident_session_key"
    private val securePrefsName = "greencity_secure_prefs"
    private val gcmTagBits = 128
    private val gcmIvBytes = 12
    private val pickImageRequestCode = 4102
    private val pickDocumentRequestCode = 4103
    private val callPermissionsRequestCode = 4104
    private val notificationPermissionRequestCode = 4105
    private val alertChannelId = "greencity_resident_alerts_v1"
    private val incomingCallChannelId = "greencity_resident_incoming_calls_v1"
    private val incomingCallNotificationId = 9101
    private val openTargetExtra = "greencity_open_target"
    private val openIncomingCallTarget = "incoming_call"
    private val openIncomingCallLink = "greencity://open-incoming-call"

    private var initialDeepLink: String? = null
    private var deepLinkSink: EventChannel.EventSink? = null
    private var callAudioEventSink: EventChannel.EventSink? = null
    private var pendingImagePickResult: MethodChannel.Result? = null
    private var pendingImageMaxBytes: Int = 10 * 1024 * 1024
    private var pendingDocumentPickResult: MethodChannel.Result? = null
    private var pendingDocumentMaxBytes: Int = 10 * 1024 * 1024
    private var pendingCallPermissionsResult: MethodChannel.Result? = null
    private var pendingNotificationPermissionResult: MethodChannel.Result? = null
    private var audioFocusRequest: AudioFocusRequest? = null
    private var ringtoneFocusRequest: AudioFocusRequest? = null
    private var proximityWakeLock: PowerManager.WakeLock? = null
    private var currentAudioRoute: String = "earpiece"
    private var callAudioActive: Boolean = false
    private var incomingRingtonePlayer: MediaPlayer? = null
    private var oneShotAlertPlayer: MediaPlayer? = null
    private var incomingRingtoneActive: Boolean = false

    private val audioFocusChangeListener = AudioManager.OnAudioFocusChangeListener { focusChange ->
        if (!callAudioActive) {
            return@OnAudioFocusChangeListener
        }
        val eventName = when (focusChange) {
            AudioManager.AUDIOFOCUS_LOSS -> "interrupted_permanent"
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> "interrupted_transient"
            AudioManager.AUDIOFOCUS_GAIN -> "resumed"
            else -> null
        }
        if (eventName != null) {
            runOnUiThread {
                callAudioEventSink?.success(hashMapOf<String, Any>("type" to eventName))
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        initialDeepLink = extractDeepLink(intent)
        ensureAlertNotificationChannel()
        ensureIncomingCallNotificationChannel()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val link = extractDeepLink(intent)
        if (link != null) {
            deepLinkSink?.success(link)
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == pickImageRequestCode) {
            val callback = pendingImagePickResult
            pendingImagePickResult = null
            if (callback == null) {
                return
            }
            if (resultCode != Activity.RESULT_OK || data?.data == null) {
                callback.success(null)
                return
            }
            handlePickedImageUri(data.data!!, pendingImageMaxBytes, callback)
            return
        }
        if (requestCode == pickDocumentRequestCode) {
            val callback = pendingDocumentPickResult
            pendingDocumentPickResult = null
            if (callback == null) {
                return
            }
            if (resultCode != Activity.RESULT_OK || data?.data == null) {
                callback.success(null)
                return
            }
            handlePickedDocumentUri(data.data!!, pendingDocumentMaxBytes, callback)
            return
        }
        super.onActivityResult(requestCode, resultCode, data)
    }

    override fun onDestroy() {
        stopOneShotNotificationSound()
        stopIncomingRingtoneSession()
        stopCallAudioSession()
        super.onDestroy()
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        if (requestCode == callPermissionsRequestCode) {
            val callback = pendingCallPermissionsResult
            pendingCallPermissionsResult = null
            if (callback != null) {
                val micGranted = ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.RECORD_AUDIO
                ) == PackageManager.PERMISSION_GRANTED
                val bluetoothGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    ContextCompat.checkSelfPermission(
                        this,
                        Manifest.permission.BLUETOOTH_CONNECT
                    ) == PackageManager.PERMISSION_GRANTED
                } else {
                    true
                }
                callback.success(
                    hashMapOf<String, Any>(
                        "microphone" to micGranted,
                        "bluetooth" to bluetoothGranted,
                    )
                )
            }
            return
        }
        if (requestCode == notificationPermissionRequestCode) {
            val callback = pendingNotificationPermissionResult
            pendingNotificationPermissionResult = null
            val granted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.POST_NOTIFICATIONS
                ) == PackageManager.PERMISSION_GRANTED
            } else {
                true
            }
            callback?.success(granted)
            return
        }
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, secureStorageChannel)
            .setMethodCallHandler { call, result ->
                handleSecureStorage(call, result)
            }

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, devicePlatformChannel)
            .setMethodCallHandler { call, result ->
                handleDevicePlatform(call, result)
            }

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, callAudioChannel)
            .setMethodCallHandler { call, result ->
                handleCallAudio(call, result)
            }

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, deepLinkEventsChannel)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    deepLinkSink = events
                }

                override fun onCancel(arguments: Any?) {
                    deepLinkSink = null
                }
            })

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, callAudioEventsChannel)
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    callAudioEventSink = events
                }

                override fun onCancel(arguments: Any?) {
                    callAudioEventSink = null
                }
            })
    }

    private fun extractDeepLink(intent: Intent?): String? {
        if (intent?.getStringExtra(openTargetExtra) == openIncomingCallTarget) {
            return openIncomingCallLink
        }
        if (intent?.action != Intent.ACTION_VIEW) {
            return null
        }
        return intent.dataString
    }

    private fun handleSecureStorage(call: MethodCall, result: MethodChannel.Result) {
        try {
            val prefs = getSharedPreferences(securePrefsName, Context.MODE_PRIVATE)
            when (call.method) {
                "write" -> {
                    val key = call.argument<String>("key")
                    val value = call.argument<String>("value")
                    if (key.isNullOrBlank() || value == null) {
                        result.error("INVALID_ARGUMENT", "Key and value are required", null)
                        return
                    }
                    prefs.edit().putString(key, encrypt(value)).apply()
                    result.success(null)
                }
                "read" -> {
                    val key = call.argument<String>("key")
                    if (key.isNullOrBlank()) {
                        result.success(null)
                        return
                    }
                    val encoded = prefs.getString(key, null)
                    result.success(encoded?.let { decryptOrNull(it) })
                }
                "delete" -> {
                    val key = call.argument<String>("key")
                    if (!key.isNullOrBlank()) {
                        prefs.edit().remove(key).apply()
                    }
                    result.success(null)
                }
                "clear" -> {
                    prefs.edit().clear().apply()
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        } catch (error: Exception) {
            result.error("SECURE_STORAGE_ERROR", error.javaClass.simpleName, null)
        }
    }

    private fun handleDevicePlatform(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "setSecureScreen" -> {
                val enabled = call.argument<Boolean>("enabled") ?: false
                runOnUiThread {
                    if (enabled) {
                        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
                    } else {
                        window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
                    }
                }
                result.success(null)
            }
            "getInitialDeepLink" -> {
                val link = initialDeepLink
                initialDeepLink = null
                result.success(link)
            }
            "pickImage" -> {
                if (pendingImagePickResult != null) {
                    result.error("PICKER_BUSY", "Image picker is already active", null)
                    return
                }
                pendingImageMaxBytes = call.argument<Int>("maxBytes") ?: (10 * 1024 * 1024)
                pendingImagePickResult = result
                val pickerIntent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "image/*"
                    putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("image/jpeg", "image/png"))
                }
                try {
                    startActivityForResult(pickerIntent, pickImageRequestCode)
                } catch (error: Exception) {
                    pendingImagePickResult = null
                    result.error("PICK_IMAGE_ERROR", error.javaClass.simpleName, null)
                }
            }
            "pickDocument" -> {
                if (pendingDocumentPickResult != null) {
                    result.error("PICKER_BUSY", "Document picker is already active", null)
                    return
                }
                pendingDocumentMaxBytes = call.argument<Int>("maxBytes") ?: (10 * 1024 * 1024)
                pendingDocumentPickResult = result
                val pickerIntent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(
                        Intent.EXTRA_MIME_TYPES,
                        arrayOf("application/pdf", "image/jpeg", "image/png")
                    )
                }
                try {
                    startActivityForResult(pickerIntent, pickDocumentRequestCode)
                } catch (error: Exception) {
                    pendingDocumentPickResult = null
                    result.error("PICK_DOCUMENT_ERROR", error.javaClass.simpleName, null)
                }
            }
            "openFileWithProvider" -> {
                val filePath = call.argument<String>("filePath")
                val mimeType = call.argument<String>("mimeType")
                if (filePath.isNullOrBlank() || mimeType.isNullOrBlank()) {
                    result.error("INVALID_ARGUMENT", "File path and MIME type are required", null)
                    return
                }
                try {
                    val downloadsRoot = File(cacheDir, "downloads").canonicalFile
                    val target = File(filePath).canonicalFile
                    if (!target.toPath().startsWith(downloadsRoot.toPath()) || !target.isFile) {
                        result.error("FORBIDDEN_PATH", "File must be in private downloads directory", null)
                        return
                    }
                    val uri = FileProvider.getUriForFile(this, "$packageName.fileprovider", target)
                    val viewIntent = Intent(Intent.ACTION_VIEW).apply {
                        setDataAndType(uri, mimeType)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    startActivity(Intent.createChooser(viewIntent, null))
                    result.success(true)
                } catch (error: Exception) {
                    result.error("OPEN_FILE_ERROR", error.javaClass.simpleName, null)
                }
            }
            "requestNotificationPermission" -> {
                ensureAlertNotificationChannel()
                if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                    ContextCompat.checkSelfPermission(
                        this,
                        Manifest.permission.POST_NOTIFICATIONS
                    ) == PackageManager.PERMISSION_GRANTED
                ) {
                    result.success(true)
                    return
                }
                if (pendingNotificationPermissionResult != null) {
                    result.success(false)
                    return
                }
                pendingNotificationPermissionResult = result
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                    notificationPermissionRequestCode
                )
            }
            "showSystemNotification" -> {
                val title = call.argument<String>("title")?.trim().orEmpty().ifEmpty { "Thông báo GreenCity" }
                val body = call.argument<String>("body")?.trim().orEmpty()
                val tag = call.argument<String>("tag")
                showAlertNotification(title, body, tag)
                result.success(true)
            }
            else -> result.notImplemented()
        }
    }

    private fun ensureAlertNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val soundUri = Uri.parse(
            "${ContentResolver.SCHEME_ANDROID_RESOURCE}://$packageName/${R.raw.notification_alert}"
        )
        val audioAttrs = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_NOTIFICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
            .build()
        val channel = NotificationChannel(
            alertChannelId,
            "Thông báo GreenCity",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Thông báo nổi bật từ Ban quản lý và Chăm sóc khách hàng"
            setSound(soundUri, audioAttrs)
            enableVibration(true)
            vibrationPattern = longArrayOf(0L, 180L, 100L, 220L)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            setShowBadge(true)
        }
        manager.createNotificationChannel(channel)
    }

    private fun ensureIncomingCallNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            incomingCallChannelId,
            "Cuộc gọi hỗ trợ GreenCity",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Hiển thị thông báo cuộc gọi thoại đến từ Chăm sóc khách hàng"
            setSound(null, null)
            enableVibration(false)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            setShowBadge(false)
        }
        manager.createNotificationChannel(channel)
    }

    private fun showIncomingCallNotification() {
        ensureIncomingCallNotificationChannel()
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (!canPostSystemNotification(manager)) {
            return
        }
        val launchIntent = (packageManager.getLaunchIntentForPackage(packageName)
            ?: Intent(this, MainActivity::class.java)).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(openTargetExtra, openIncomingCallTarget)
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            incomingCallNotificationId,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification = Notification.Builder(this, incomingCallChannelId)
            .setSmallIcon(R.drawable.ic_stat_greencity)
            .setContentTitle("Cuộc gọi thoại đến")
            .setContentText("Nhân viên Chăm sóc khách hàng đang gọi · Nhấn để mở và nghe máy")
            .setCategory(Notification.CATEGORY_CALL)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(true)
            .setAutoCancel(false)
            .setContentIntent(pendingIntent)
            .build()
        try {
            manager.notify(incomingCallNotificationId, notification)
        } catch (_: Exception) {
        }
    }

    private fun cancelIncomingCallNotification() {
        try {
            val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            manager.cancel(incomingCallNotificationId)
        } catch (_: Exception) {
        }
    }

    private fun canPostSystemNotification(manager: NotificationManager): Boolean {
        if (!manager.areNotificationsEnabled()) {
            return false
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            return ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
        }
        return true
    }

    private fun showAlertNotification(title: String, body: String, tag: String?) {
        ensureAlertNotificationChannel()
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (!canPostSystemNotification(manager)) {
            playOneShotNotificationSound()
            return
        }
        val rawId = if (!tag.isNullOrBlank()) {
            (tag.hashCode() and 0x7fffffff).coerceAtLeast(1000)
        } else {
            ((System.currentTimeMillis() % 100000L).toInt() + 1000)
        }
        val notificationId = if (rawId == incomingCallNotificationId) rawId + 1 else rawId
        val launchIntent = (packageManager.getLaunchIntentForPackage(packageName)
            ?: Intent(this, MainActivity::class.java)).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            notificationId,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val builder = Notification.Builder(this, alertChannelId)
            .setSmallIcon(R.drawable.ic_stat_greencity)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(Notification.BigTextStyle().bigText(body))
            .setCategory(Notification.CATEGORY_MESSAGE)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setAutoCancel(true)
            .setOnlyAlertOnce(false)
            .setContentIntent(pendingIntent)
        try {
            manager.notify(notificationId, builder.build())
        } catch (_: Exception) {
            playOneShotNotificationSound()
        }
    }

    private fun stopOneShotNotificationSound() {
        val player = oneShotAlertPlayer
        oneShotAlertPlayer = null
        if (player != null) {
            try {
                if (player.isPlaying) {
                    player.stop()
                }
            } catch (_: Exception) {
            }
            try {
                player.release()
            } catch (_: Exception) {
            }
        }
    }

    private fun playOneShotNotificationSound() {
        if (callAudioActive || incomingRingtoneActive) {
            return
        }
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        if (audioManager.ringerMode != AudioManager.RINGER_MODE_NORMAL) {
            return
        }
        stopOneShotNotificationSound()
        var player: MediaPlayer? = null
        try {
            val created = MediaPlayer()
            player = created
            val attrs = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build()
            created.setAudioAttributes(attrs)
            resources.openRawResourceFd(R.raw.notification_alert).use { afd ->
                created.setDataSource(afd.fileDescriptor, afd.startOffset, afd.length)
            }
            created.setOnCompletionListener { finished ->
                if (oneShotAlertPlayer === finished) {
                    oneShotAlertPlayer = null
                }
                try {
                    finished.release()
                } catch (_: Exception) {
                }
            }
            created.setOnErrorListener { failed, _, _ ->
                if (oneShotAlertPlayer === failed) {
                    oneShotAlertPlayer = null
                }
                try {
                    failed.release()
                } catch (_: Exception) {
                }
                true
            }
            created.prepare()
            oneShotAlertPlayer = created
            created.start()
        } catch (_: Exception) {
            if (oneShotAlertPlayer === player) {
                oneShotAlertPlayer = null
            }
            try {
                player?.release()
            } catch (_: Exception) {
            }
        }
    }

    private fun handleCallAudio(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "requestCallPermissions" -> {
                val needed = mutableListOf<String>()
                if (ContextCompat.checkSelfPermission(
                        this,
                        Manifest.permission.RECORD_AUDIO
                    ) != PackageManager.PERMISSION_GRANTED
                ) {
                    needed.add(Manifest.permission.RECORD_AUDIO)
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
                    ContextCompat.checkSelfPermission(
                        this,
                        Manifest.permission.BLUETOOTH_CONNECT
                    ) != PackageManager.PERMISSION_GRANTED
                ) {
                    needed.add(Manifest.permission.BLUETOOTH_CONNECT)
                }
                if (needed.isEmpty()) {
                    result.success(hashMapOf<String, Any>("microphone" to true, "bluetooth" to true))
                    return
                }
                if (pendingCallPermissionsResult != null) {
                    result.error("PERMISSION_BUSY", "Call permission request already active", null)
                    return
                }
                pendingCallPermissionsResult = result
                ActivityCompat.requestPermissions(this, needed.toTypedArray(), callPermissionsRequestCode)
            }
            "startCallAudio" -> {
                val route = call.argument<String>("route") ?: "earpiece"
                val granted = startCallAudioSession(route)
                result.success(
                    hashMapOf<String, Any>(
                        "focusGranted" to granted,
                        "route" to currentAudioRoute,
                        "availableRoutes" to availableCallRoutes(),
                    )
                )
            }
            "setAudioRoute" -> {
                val route = call.argument<String>("route") ?: "earpiece"
                applyCallAudioRoute(route)
                result.success(
                    hashMapOf<String, Any>(
                        "route" to currentAudioRoute,
                        "availableRoutes" to availableCallRoutes(),
                    )
                )
            }
            "stopCallAudio" -> {
                stopCallAudioSession()
                result.success(null)
            }
            "startIncomingRingtone" -> {
                startIncomingRingtoneSession()
                result.success(null)
            }
            "stopIncomingRingtone" -> {
                stopIncomingRingtoneSession()
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    private fun startIncomingRingtoneSession() {
        if (callAudioActive || incomingRingtoneActive) return
        stopOneShotNotificationSound()
        incomingRingtoneActive = true
        showIncomingCallNotification()
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val ringerMode = audioManager.ringerMode
        if (ringerMode == AudioManager.RINGER_MODE_SILENT) {
            return
        }
        if (ringerMode == AudioManager.RINGER_MODE_NORMAL) {
            var player: MediaPlayer? = null
            try {
                val attrs = AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build()
                val focusRequest = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                    .setAudioAttributes(attrs)
                    .build()
                ringtoneFocusRequest = focusRequest
                audioManager.requestAudioFocus(focusRequest)
                val created = MediaPlayer()
                player = created
                created.setAudioAttributes(attrs)
                resources.openRawResourceFd(R.raw.incoming_call_ringtone).use { afd ->
                    created.setDataSource(afd.fileDescriptor, afd.startOffset, afd.length)
                }
                created.isLooping = true
                created.prepare()
                incomingRingtonePlayer = created
                created.start()
            } catch (_: Exception) {
                if (incomingRingtonePlayer === player) {
                    incomingRingtonePlayer = null
                }
                try {
                    player?.release()
                } catch (_: Exception) {
                }
                ringtoneFocusRequest?.let { req ->
                    audioManager.abandonAudioFocusRequest(req)
                }
                ringtoneFocusRequest = null
            }
        }
        startRingtoneVibration()
    }

    private fun stopIncomingRingtoneSession() {
        incomingRingtoneActive = false
        cancelIncomingCallNotification()
        val player = incomingRingtonePlayer
        incomingRingtonePlayer = null
        if (player != null) {
            try {
                if (player.isPlaying) {
                    player.stop()
                }
            } catch (_: Exception) {
            }
            try {
                player.release()
            } catch (_: Exception) {
            }
        }
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        ringtoneFocusRequest?.let { req ->
            audioManager.abandonAudioFocusRequest(req)
        }
        ringtoneFocusRequest = null
        stopRingtoneVibration()
    }

    private fun resolveVibrator(): Vibrator? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            (getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
        }
    }

    private fun startRingtoneVibration() {
        try {
            val vibrator = resolveVibrator() ?: return
            if (!vibrator.hasVibrator()) return
            val effect = VibrationEffect.createWaveform(longArrayOf(0L, 450L, 1200L), 0)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                val attrs = VibrationAttributes.createForUsage(VibrationAttributes.USAGE_RINGTONE)
                vibrator.vibrate(effect, attrs)
            } else {
                val attrs = AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build()
                @Suppress("DEPRECATION")
                vibrator.vibrate(effect, attrs)
            }
        } catch (_: Exception) {
        }
    }

    private fun stopRingtoneVibration() {
        try {
            resolveVibrator()?.cancel()
        } catch (_: Exception) {
        }
    }

    private fun startCallAudioSession(initialRoute: String): Boolean {
        stopIncomingRingtoneSession()
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val attrs = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
            .build()
        val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
            .setAudioAttributes(attrs)
            .setOnAudioFocusChangeListener(audioFocusChangeListener)
            .build()
        audioFocusRequest = request
        val focusResult = audioManager.requestAudioFocus(request)
        if (focusResult != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            audioManager.abandonAudioFocusRequest(request)
            audioFocusRequest = null
            return false
        }
        audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
        callAudioActive = true
        applyCallAudioRoute(initialRoute)
        return true
    }

    private fun stopCallAudioSession() {
        stopIncomingRingtoneSession()
        if (!callAudioActive) return
        callAudioActive = false
        releaseProximityWakeLock()
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            audioManager.clearCommunicationDevice()
        } else {
            resetLegacyAudioRouting(audioManager)
        }
        audioManager.mode = AudioManager.MODE_NORMAL
        audioFocusRequest?.let { req ->
            audioManager.abandonAudioFocusRequest(req)
        }
        audioFocusRequest = null
        currentAudioRoute = "earpiece"
    }

    private fun availableCallRoutes(): List<String> {
        val routes = mutableListOf("earpiece", "speaker")
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val hasBluetooth = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            audioManager.availableCommunicationDevices.any { device ->
                device.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                    device.type == AudioDeviceInfo.TYPE_BLE_HEADSET
            }
        } else {
            audioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any { device ->
                device.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
            }
        }
        if (hasBluetooth) {
            routes.add("bluetooth")
        }
        return routes
    }

    private fun applyCallAudioRoute(route: String) {
        val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val devices = audioManager.availableCommunicationDevices
            val target = when (route) {
                "speaker" -> devices.firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                "bluetooth" -> devices.firstOrNull {
                    it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                        it.type == AudioDeviceInfo.TYPE_BLE_HEADSET
                }
                else -> devices.firstOrNull {
                    it.type == AudioDeviceInfo.TYPE_WIRED_HEADSET ||
                        it.type == AudioDeviceInfo.TYPE_USB_HEADSET ||
                        it.type == AudioDeviceInfo.TYPE_BUILTIN_EARPIECE
                }
            }
            if (target != null) {
                if (audioManager.setCommunicationDevice(target)) {
                    currentAudioRoute = route
                }
            } else {
                audioManager.clearCommunicationDevice()
                currentAudioRoute = "earpiece"
            }
        } else {
            applyLegacyAudioRouting(audioManager, route)
            currentAudioRoute = route
        }
        if (callAudioActive && currentAudioRoute == "earpiece") {
            acquireProximityWakeLock()
        } else {
            releaseProximityWakeLock()
        }
    }

    @Suppress("DEPRECATION")
    private fun applyLegacyAudioRouting(audioManager: AudioManager, route: String) {
        when (route) {
            "speaker" -> {
                audioManager.stopBluetoothSco()
                audioManager.isBluetoothScoOn = false
                audioManager.isSpeakerphoneOn = true
            }
            "bluetooth" -> {
                audioManager.isSpeakerphoneOn = false
                audioManager.startBluetoothSco()
                audioManager.isBluetoothScoOn = true
            }
            else -> {
                audioManager.stopBluetoothSco()
                audioManager.isBluetoothScoOn = false
                audioManager.isSpeakerphoneOn = false
            }
        }
    }

    @Suppress("DEPRECATION")
    private fun resetLegacyAudioRouting(audioManager: AudioManager) {
        audioManager.stopBluetoothSco()
        audioManager.isBluetoothScoOn = false
        audioManager.isSpeakerphoneOn = false
    }

    private fun acquireProximityWakeLock() {
        val powerManager = getSystemService(Context.POWER_SERVICE) as PowerManager
        if (!powerManager.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK)) {
            return
        }
        val lock = proximityWakeLock ?: powerManager.newWakeLock(
            PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK,
            "greencity:call_proximity"
        ).also { proximityWakeLock = it }
        if (!lock.isHeld) {
            lock.acquire(60L * 60L * 1000L)
        }
    }

    private fun releaseProximityWakeLock() {
        val lock = proximityWakeLock ?: return
        if (lock.isHeld) {
            lock.release(PowerManager.RELEASE_FLAG_WAIT_FOR_NO_PROXIMITY)
        }
    }

    private fun handlePickedImageUri(
        uri: Uri,
        maxBytes: Int,
        result: MethodChannel.Result,
    ) {
        try {
            val resolvedMime = contentResolver.getType(uri)?.lowercase() ?: "image/jpeg"
            val mimeType = if (resolvedMime == "image/png") "image/png" else "image/jpeg"
            val fileName = queryDisplayName(uri) ?: if (mimeType == "image/png") "image.png" else "image.jpg"
            val bytes = readBoundedBytes(uri, maxBytes)
            if (bytes == null) {
                result.error("FILE_TOO_LARGE", "Image exceeds maximum allowed size", null)
                return
            }
            result.success(
                hashMapOf<String, Any>(
                    "fileName" to fileName,
                    "mimeType" to mimeType,
                    "bytes" to bytes,
                )
            )
        } catch (error: Exception) {
            result.error("READ_IMAGE_ERROR", error.javaClass.simpleName, null)
        }
    }

    private fun handlePickedDocumentUri(
        uri: Uri,
        maxBytes: Int,
        result: MethodChannel.Result,
    ) {
        try {
            val resolvedMime = contentResolver.getType(uri)?.lowercase() ?: "application/pdf"
            val mimeType = when (resolvedMime) {
                "application/pdf", "image/png", "image/jpeg" -> resolvedMime
                else -> "application/pdf"
            }
            val defaultName = when (mimeType) {
                "image/png" -> "document.png"
                "image/jpeg" -> "document.jpg"
                else -> "document.pdf"
            }
            val fileName = queryDisplayName(uri) ?: defaultName
            val bytes = readBoundedBytes(uri, maxBytes)
            if (bytes == null) {
                result.error("FILE_TOO_LARGE", "Document exceeds maximum allowed size", null)
                return
            }
            result.success(
                hashMapOf<String, Any>(
                    "fileName" to fileName,
                    "mimeType" to mimeType,
                    "bytes" to bytes,
                )
            )
        } catch (error: Exception) {
            result.error("READ_DOCUMENT_ERROR", error.javaClass.simpleName, null)
        }
    }

    private fun queryDisplayName(uri: Uri): String? {
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (index >= 0) {
                    val raw = cursor.getString(index)
                    if (!raw.isNullOrBlank()) {
                        return File(raw).name
                    }
                }
            }
        }
        return null
    }

    private fun readBoundedBytes(uri: Uri, maxBytes: Int): ByteArray? {
        contentResolver.openInputStream(uri)?.use { stream ->
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(16384)
            var total = 0
            while (true) {
                val count = stream.read(buffer)
                if (count < 0) {
                    break
                }
                total += count
                if (total > maxBytes) {
                    return null
                }
                output.write(buffer, 0, count)
            }
            return output.toByteArray()
        }
        return null
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance("AndroidKeyStore")
        keyStore.load(null)
        val existing = keyStore.getKey(keystoreAlias, null) as? SecretKey
        if (existing != null) {
            return existing
        }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        val spec = KeyGenParameterSpec.Builder(
            keystoreAlias,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        generator.init(spec)
        return generator.generateKey()
    }

    private fun encrypt(plaintext: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plaintext.toByteArray(StandardCharsets.UTF_8))
        val combined = ByteArray(iv.size + ciphertext.size)
        System.arraycopy(iv, 0, combined, 0, iv.size)
        System.arraycopy(ciphertext, 0, combined, iv.size, ciphertext.size)
        return Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun decryptOrNull(encoded: String): String? {
        return try {
            val combined = Base64.decode(encoded, Base64.NO_WRAP)
            if (combined.size <= gcmIvBytes) {
                return null
            }
            val iv = combined.copyOfRange(0, gcmIvBytes)
            val ciphertext = combined.copyOfRange(gcmIvBytes, combined.size)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(gcmTagBits, iv))
            String(cipher.doFinal(ciphertext), StandardCharsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }
}
