package vn.greencity.ops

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
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.ExifInterface
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.view.WindowManager
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.KeyStore
import java.security.MessageDigest
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class MainActivity : FlutterActivity() {
    private val io = Executors.newSingleThreadExecutor()
    private val alertChannelId = "greencity_ops_alerts_v1"
    private val notificationPermissionRequestCode = 18
    private var camera: MethodChannel.Result? = null
    private var pendingNotificationPermission: MethodChannel.Result? = null
    private var oneShotAlertPlayer: MediaPlayer? = null
    private val capture get() = File(cacheDir, "capture/field.jpg")

    override fun onCreate(savedInstanceState: Bundle?) {
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        super.onCreate(savedInstanceState)
        capture.delete()
        ensureAlertNotificationChannel()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "vn.greencity.ops/private")
            .setMethodCallHandler { call, result ->
                if (call.method == "capture") {
                    if (camera != null) {
                        result.error("BUSY", null, null)
                        return@setMethodCallHandler
                    }
                    try {
                        capture.parentFile?.mkdirs()
                        val uri = FileProvider.getUriForFile(this, "$packageName.capture", capture)
                        val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                            .putExtra(MediaStore.EXTRA_OUTPUT, uri)
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
                        camera = result
                        startActivityForResult(intent, 17)
                    } catch (_: Exception) {
                        camera = null
                        capture.delete()
                        result.error("CAMERA", null, null)
                    }
                    return@setMethodCallHandler
                }
                if (call.method == "requestNotificationPermission") {
                    ensureAlertNotificationChannel()
                    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                        ContextCompat.checkSelfPermission(
                            this,
                            Manifest.permission.POST_NOTIFICATIONS
                        ) == PackageManager.PERMISSION_GRANTED
                    ) {
                        result.success(true)
                        return@setMethodCallHandler
                    }
                    if (pendingNotificationPermission != null) {
                        result.success(false)
                        return@setMethodCallHandler
                    }
                    pendingNotificationPermission = result
                    ActivityCompat.requestPermissions(
                        this,
                        arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                        notificationPermissionRequestCode
                    )
                    return@setMethodCallHandler
                }
                if (call.method == "showSystemNotification") {
                    val title = call.argument<String>("title")?.trim().orEmpty().ifEmpty { "Thông báo GreenCity Ops" }
                    val body = call.argument<String>("body")?.trim().orEmpty()
                    val tag = call.argument<String>("tag")
                    showAlertNotification(title, body, tag)
                    result.success(true)
                    return@setMethodCallHandler
                }
                val scope = call.argument<String>("scope")
                if (scope == null || call.method !in listOf("read", "write", "delete")) {
                    result.notImplemented()
                    return@setMethodCallHandler
                }
                val bytes = call.argument<ByteArray>("bytes")
                execute(result) {
                    val aad = scope.toByteArray()
                    val id = MessageDigest.getInstance("SHA-256").digest(aad).joinToString("") { "%02x".format(it) }
                    val file = AtomicFile(File(noBackupFilesDir, id))
                    when (call.method) {
                        "read" -> if (!file.baseFile.exists()) null else {
                            val data = file.readFully()
                            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data.copyOfRange(0, 12)))
                            cipher.updateAAD(aad)
                            cipher.doFinal(data, 12, data.size - 12)
                        }
                        "write" -> {
                            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                            cipher.init(Cipher.ENCRYPT_MODE, key())
                            cipher.updateAAD(aad)
                            val encrypted = cipher.doFinal(requireNotNull(bytes))
                            val stream = file.startWrite()
                            try {
                                stream.write(cipher.iv)
                                stream.write(encrypted)
                                file.finishWrite(stream)
                            } catch (e: Exception) {
                                file.failWrite(stream)
                                throw e
                            }
                            null
                        }
                        else -> { file.delete(); null }
                    }
                }
            }
    }

    private fun key(): SecretKey {
        val alias = "ops_v1"
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).build())
        return generator.generateKey()
    }

    private fun execute(result: MethodChannel.Result, block: () -> ByteArray?) {
        io.execute {
            try {
                val bytes = block()
                runOnUiThread { result.success(bytes) }
            } catch (_: Exception) {
                runOnUiThread { result.error("PRIVATE_DATA", null, null) }
            }
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode != 17) {
            super.onActivityResult(requestCode, resultCode, data)
            return
        }
        val result = camera
        if (result == null) { capture.delete(); return }
        execute(result) {
            try {
                if (resultCode != Activity.RESULT_OK) return@execute null
                val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeFile(capture.path, opts)
                require(opts.outWidth > 0 && opts.outHeight > 0)
                while (maxOf(opts.outWidth, opts.outHeight) / opts.inSampleSize.coerceAtLeast(1) > 2400) {
                    opts.inSampleSize = opts.inSampleSize.coerceAtLeast(1) * 2
                }
                opts.inJustDecodeBounds = false
                val source = requireNotNull(BitmapFactory.decodeFile(capture.path, opts))
                val orientation = ExifInterface(capture.path).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1)
                val rotation = when (orientation) { 6 -> 90f; 3 -> 180f; 8 -> 270f; else -> 0f }
                val image = Bitmap.createBitmap(source, 0, 0, source.width, source.height,
                    Matrix().apply { postRotate(rotation) }, true)
                val output = ByteArrayOutputStream()
                require(image.compress(Bitmap.CompressFormat.JPEG, 88, output))
                if (source != image) source.recycle()
                image.recycle()
                output.toByteArray()
            } finally {
                capture.delete()
                runOnUiThread { camera = null }
            }
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        if (requestCode == notificationPermissionRequestCode) {
            val callback = pendingNotificationPermission
            pendingNotificationPermission = null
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
            "Thông báo vận hành GreenCity",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Thông báo nổi bật về phiếu công việc, lịch hẹn và tuần tra"
            setSound(soundUri, audioAttrs)
            enableVibration(true)
            vibrationPattern = longArrayOf(0L, 180L, 100L, 220L)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            setShowBadge(true)
        }
        manager.createNotificationChannel(channel)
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
        val notificationId = if (!tag.isNullOrBlank()) {
            (tag.hashCode() and 0x7fffffff).coerceAtLeast(1000)
        } else {
            ((System.currentTimeMillis() % 100000L).toInt() + 1000)
        }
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
            .setSmallIcon(R.drawable.ic_stat_ops)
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

    override fun onDestroy() {
        stopOneShotNotificationSound()
        io.shutdown()
        super.onDestroy()
    }
}
