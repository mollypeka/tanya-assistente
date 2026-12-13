package com.mollypeka.tanya.device.capture

import android.app.Activity
import android.app.Notification
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.access.TanyaAccessibility

/**
 * Captura da tela por MediaProjection (com o seu consentimento).
 * É o plano B: no Android 11+ a Tanya prefere o print do serviço de acessibilidade, que não pede de novo.
 */
class CaptureConsentActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mpm = getSystemService(MediaProjectionManager::class.java)
        @Suppress("DEPRECATION")
        startActivityForResult(mpm.createScreenCaptureIntent(), 7)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode == RESULT_OK && data != null) {
            val i = Intent(this, CaptureService::class.java).putExtra("codigo", resultCode).putExtra("dados", data)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) startForegroundService(i) else startService(i)
        }
        finish()
    }
}

class CaptureService : Service() {
    private var projecao: MediaProjection? = null
    private var leitor: ImageReader? = null
    private var tela: VirtualDisplay? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val notif = Notification.Builder(this, TanyaApp.CANAL_PONTE)
            .setContentTitle("Tanya pode ver a tela")
            .setContentText("Captura de tela autorizada por você")
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(2, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        } else {
            startForeground(2, notif)
        }
        val codigo = intent?.getIntExtra("codigo", 0) ?: 0
        @Suppress("DEPRECATION")
        val dados: Intent? = intent?.getParcelableExtra("dados")
        if (dados != null) iniciar(codigo, dados)
        return START_NOT_STICKY
    }

    private fun iniciar(codigo: Int, dados: Intent) {
        val mpm = getSystemService(MediaProjectionManager::class.java)
        val p = mpm.getMediaProjection(codigo, dados) ?: return
        p.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() {
                parar()
            }
        }, Handler(Looper.getMainLooper()))
        val m = resources.displayMetrics
        val r = ImageReader.newInstance(m.widthPixels, m.heightPixels, PixelFormat.RGBA_8888, 2)
        tela = p.createVirtualDisplay("tanya", m.widthPixels, m.heightPixels, m.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, r.surface, null, null)
        projecao = p
        leitor = r
        atual = this
    }

    fun capturar(): ByteArray? {
        val img = leitor?.acquireLatestImage() ?: return null
        return try {
            val plano = img.planes[0]
            val passoPixel = plano.pixelStride
            val passoLinha = plano.rowStride
            val largura = img.width + (passoLinha - passoPixel * img.width) / passoPixel
            val bmp = Bitmap.createBitmap(largura, img.height, Bitmap.Config.ARGB_8888)
            bmp.copyPixelsFromBuffer(plano.buffer)
            TanyaAccessibility.reduzirPng(Bitmap.createBitmap(bmp, 0, 0, img.width, img.height))
        } finally {
            img.close()
        }
    }

    fun parar() {
        tela?.release()
        leitor?.close()
        projecao?.stop()
        tela = null
        leitor = null
        projecao = null
        if (atual === this) atual = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        if (atual === this) atual = null
        super.onDestroy()
    }

    companion object {
        @Volatile
        var atual: CaptureService? = null
            private set

        fun pedirPermissao(context: Context) {
            context.startActivity(Intent(context, CaptureConsentActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }
}

/** Pega um print: acessibilidade (Android 11+) e, se não der, MediaProjection. */
object Print {
    suspend fun png(): ByteArray? =
        TanyaAccessibility.atual?.printPng() ?: CaptureService.atual?.capturar()
}
