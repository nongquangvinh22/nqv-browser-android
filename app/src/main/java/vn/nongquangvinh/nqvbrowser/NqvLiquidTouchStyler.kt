package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.util.Log
import android.view.ViewGroup
import android.view.animation.DecelerateInterpolator
import android.widget.AbsSeekBar
import android.widget.CompoundButton
import android.widget.HorizontalScrollView
import android.widget.ScrollView
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.webkit.WebView
import androidx.dynamicanimation.animation.DynamicAnimation
import androidx.dynamicanimation.animation.SpringAnimation
import androidx.dynamicanimation.animation.SpringForce
import com.example.liquidglass.GlassMaterial
import com.example.liquidglass.LiquidGlassView
import java.util.WeakHashMap
import kotlin.math.max
import kotlin.math.min

/**
 * Installs touch-reactive liquid-glass surfaces on native browser controls.
 *
 * Android 13+ uses QWEA0's AGSL lens pipeline for a small, bounded set of visible
 * primary controls. Android 10-12 and the remaining controls use a lightweight
 * spring + radial-rim fallback. No continuous blur loop is enabled.
 */
internal object NqvLiquidTouchStyler {
    private val passiveViews = WeakHashMap<View, NqvTouchHaloDrawable>()
    private const val NATIVE_SURFACE_LIMIT = 12

    fun install(root: View?, nativeSurfaceLimit: Int = NATIVE_SURFACE_LIMIT) {
        if (root == null) return
        val activityManager = root.context.getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager
        val powerManager = root.context.getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
        val emulator = isEmulatorBuild()
        // QWEA's blur path is GPU-backed from API 31 onward. Avoid its CPU
        // pixel-processing path on Android 10/11, where only the spring/rim
        // material should run.
        val allowNativeLens = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            !emulator &&
            root.isHardwareAccelerated &&
            !activityManager.isLowRamDevice &&
            !powerManager.isPowerSaveMode
        if (emulator) {
            Log.i("NQV-LiquidTouch", "RENDERER_FALLBACK|reason=emulator|renderer=spring_radial")
        }
        val selectedLimit = if (allowNativeLens) {
            nativeSurfaceLimit.coerceIn(0, NATIVE_SURFACE_LIMIT)
        } else 0
        Log.i(
            "NQV-LiquidTouch",
            "RENDERER_SELECTION|api=${Build.VERSION.SDK_INT}|emulator=$emulator|" +
                "hardware=${root.isHardwareAccelerated}|lowRam=${activityManager.isLowRamDevice}|" +
                "powerSave=${powerManager.isPowerSaveMode}|nativeLimit=$selectedLimit|" +
                "renderer=" + when {
                    emulator -> "spring_radial_emulator"
                    !allowNativeLens -> "spring_radial_fallback"
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU -> "qwea_sdf_agsl"
                    else -> "qwea_gpu_rendereffect"
                }
        )
        val state = InstallState(selectedLimit)
        if (root is ViewGroup) {
            installInto(root, state)
        } else {
            attachPassive(root, springScale = false)
        }
    }

    fun updateGlassTheme(root: View?, dark: Boolean, excluded: View? = null) {
        if (root == null) return
        fun visit(view: View) {
            if (view is NqvFallbackTouchContainer) {
                view.refreshGlassTheme()
            }
            if (view !== excluded && view is LiquidGlassView) {
                view.glassTint = if (view is NqvQweaTouchContainer) {
                    if (dark) Color.argb(28, 47, 62, 91) else Color.argb(28, 255, 255, 255)
                } else {
                    if (dark) Color.argb(26, 47, 62, 91) else Color.argb(22, 255, 255, 255)
                }
                view.invalidate()
            }
            if (view is ViewGroup) {
                for (index in 0 until view.childCount) visit(view.getChildAt(index))
            }
        }
        visit(root)
    }

    private fun isEmulatorBuild(): Boolean {
        val fingerprint = Build.FINGERPRINT.lowercase()
        val model = Build.MODEL.lowercase()
        val product = Build.PRODUCT.lowercase()
        val hardware = Build.HARDWARE.lowercase()
        return fingerprint.startsWith("generic") || fingerprint.contains("emulator") ||
            model.contains("emulator") || model.contains("sdk_gphone") ||
            product.contains("sdk_gphone") || hardware == "goldfish" || hardware == "ranchu"
    }

    private data class InstallState(
        var nativeSurfacesRemaining: Int
    )

    private fun installInto(
        parent: ViewGroup,
        state: InstallState,
        insideScrollableAncestor: Boolean = false
    ) {
        val descendantsInsideScrollableContainer = insideScrollableAncestor ||
            parent is ScrollView || parent is HorizontalScrollView
        var index = 0
        while (index < parent.childCount) {
            val child = parent.getChildAt(index)
            if (child is NqvQweaTouchContainer || child is NqvFallbackTouchContainer) {
                index++
                continue
            }

            when {
                child is EditText || child is WebView || child is ProgressBar -> {
                    // Never steal the address field, WebView gestures or progress drawing.
                    index++
                }
                child is CompoundButton -> {
                    // Preserve native toggle handling but add a small spring and touch lens.
                    attachPassive(child, springScale = true)
                    index++
                }
                child is AbsSeekBar -> {
                    // Keep slider scrubbing precise; use only the passive finger glow.
                    attachPassive(child, springScale = false)
                    index++
                }
                isAtomicClickTarget(child) -> {
                    if (!NqvLiquidTouchStylingPolicy.shouldWrapAtomicClickTarget(
                            descendantsInsideScrollableContainer
                        )
                    ) {
                        // A clickable wrapper inside a ScrollView can become the touch
                        // target before a drag begins. Keep the original click row in the
                        // scroll chain and add only a non-consuming halo/spring listener.
                        attachPassive(child, springScale = true)
                        index++
                    } else {
                        val parentParams = child.layoutParams
                        val oldBackground = child.background
                        val wrapper = createContainer(child.context, state)
                        wrapper.minimumWidth = child.minimumWidth
                        wrapper.minimumHeight = child.minimumHeight
                        // The wrapped child already owns its accessible label and click action.
                        // Exposing the same label on the visual wrapper creates duplicate nodes
                        // in TalkBack/UIAutomator (for example two identical "Close tab" actions).
                        wrapper.contentDescription = null
                        wrapper.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                        wrapper.isEnabled = child.isEnabled
                        wrapper.background = oldBackground ?: fallbackSurface(child.context)
                        if (wrapper is NqvFallbackTouchContainer) {
                            wrapper.usesStylerFallbackSurface = oldBackground == null
                        }
                        child.background = null
                        wrapper.setOnClickListener {
                            if (child.isEnabled) child.performClick()
                        }
                        // A View cannot be attached to two parents. Detach first, then
                        // place it inside the glass surface and reinsert at its old index.
                        parent.removeViewAt(index)
                        wrapper.addView(
                            child,
                            FrameLayout.LayoutParams(
                                ViewGroup.LayoutParams.MATCH_PARENT,
                                ViewGroup.LayoutParams.MATCH_PARENT
                            )
                        )
                        parent.addView(wrapper, index, parentParams)
                        index++
                    }
                }
                else -> {
                    if (child.isClickable || child.isLongClickable) {
                        attachPassive(child, springScale = child.isClickable)
                    }
                    if (child is ViewGroup) {
                        installInto(child, state, descendantsInsideScrollableContainer)
                    }
                    index++
                }
            }
        }
    }

    private fun isAtomicClickTarget(view: View): Boolean {
        if (!view.isClickable || !view.isEnabled) return false
        if (view.isLongClickable) return false
        if (view is EditText || view is WebView || view is CompoundButton ||
            view is AbsSeekBar || view is ProgressBar
        ) return false
        return !hasClickableDescendant(view)
    }

    private fun hasClickableDescendant(view: View): Boolean {
        val group = view as? ViewGroup ?: return false
        for (index in 0 until group.childCount) {
            val child = group.getChildAt(index)
            if (child.isClickable || child.isLongClickable || hasClickableDescendant(child)) {
                return true
            }
        }
        return false
    }

    private fun createContainer(context: Context, state: InstallState): FrameLayout {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            state.nativeSurfacesRemaining > 0
        ) {
            val native = runCatching { NqvQweaTouchContainer(context) }.getOrNull()
            if (native != null) {
                state.nativeSurfacesRemaining--
                return native
            }
        }
        return NqvFallbackTouchContainer(context)
    }

    private fun attachPassive(view: View, springScale: Boolean) {
        if (passiveViews.containsKey(view)) return
        val halo = NqvTouchHaloDrawable(view.resources.displayMetrics.density)
        val scaleXSpring = if (springScale) SpringAnimation(view, DynamicAnimation.SCALE_X).apply {
            spring = SpringForce(1f).setDampingRatio(0.72f).setStiffness(520f)
        } else null
        val scaleYSpring = if (springScale) SpringAnimation(view, DynamicAnimation.SCALE_Y).apply {
            spring = SpringForce(1f).setDampingRatio(0.72f).setStiffness(520f)
        } else null
        fun animateScale(target: Float) {
            val forceX = SpringForce(target).setDampingRatio(0.72f).setStiffness(520f)
            val forceY = SpringForce(target).setDampingRatio(0.72f).setStiffness(520f)
            scaleXSpring?.spring = forceX
            scaleYSpring?.spring = forceY
            scaleXSpring?.animateToFinalPosition(target)
            scaleYSpring?.animateToFinalPosition(target)
        }
        passiveViews[view] = halo
        view.overlay.add(halo)
        view.addOnLayoutChangeListener { changed, _, _, _, _, _, _, _, _ ->
            halo.setBounds(0, 0, changed.width, changed.height)
        }
        view.setOnTouchListener { target, event ->
            halo.onTouch(event)
            if (springScale) {
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> animateScale(0.95f)
                    MotionEvent.ACTION_UP -> {
                        animateScale(1f)
                        if (event.x >= 0f && event.x <= target.width &&
                            event.y >= 0f && event.y <= target.height
                        ) {
                            target.performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
                        }
                    }
                    MotionEvent.ACTION_CANCEL -> animateScale(1f)
                }
            }
            false
        }
        view.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(v: View) {
                halo.setBounds(0, 0, v.width, v.height)
            }

            override fun onViewDetachedFromWindow(v: View) {
                v.overlay.remove(halo)
                v.setOnTouchListener(null)
                scaleXSpring?.cancel()
                scaleYSpring?.cancel()
                passiveViews.remove(v)
            }
        })
    }

    internal fun fallbackSurface(context: Context): Drawable {
        val dark = runCatching {
            context.getSharedPreferences("nqv_browser", Context.MODE_PRIVATE)
                .getBoolean("dark_glass_enabled", false)
        }.getOrDefault(false)
        return GradientDrawable(
            GradientDrawable.Orientation.TOP_BOTTOM,
            if (dark) intArrayOf(
                Color.argb(128, 72, 88, 118),
                Color.argb(92, 34, 47, 70)
            ) else intArrayOf(
                Color.argb(126, 255, 255, 255),
                Color.argb(86, 231, 241, 255)
            )
        ).apply {
            setStroke(dp(context, 1f), if (dark) {
                Color.argb(220, 220, 232, 255)
            } else {
                Color.argb(224, 255, 255, 255)
            })
            cornerRadius = dp(context, 18f).toFloat()
        }
    }

    private fun dp(context: Context, value: Float): Int =
        (value * context.resources.displayMetrics.density).toInt().coerceAtLeast(1)
}

private class NqvQweaTouchContainer(context: Context) : LiquidGlassView(context) {
    init {
        useShaderPipeline = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
        useHardwareBlurWhenPossible = true
        enableBackdropBlur = true
        material = GlassMaterial.REGULAR
        enableChromaticAberration = false
        // Chromatic dispersion is confined to the API 33+ SDF lens path.
        // API 31/32 stays on RenderEffect so it never falls back to CPU pixels.
        enableChromaticDispersion = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
        enableEdgeHighlight = true
        edgeHighlightOpacity = 88f
        edgeHighlightBorderWidth = 1.25f
        enableSensorHighlight = false
        enableAdaptiveTint = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
        enableDynamicBackground = true
        cornerRadius = dp(16f)
        enablePressEffect = true
        pressScale = 0.95f
        elasticity = 0.42f
        bevelWidth = dp(6f)
        refractionHeight = dp(14f)
        refractionFalloff = 1.8f
        dispersionStrength = 0.018f
        glassTint = if (
            context.getSharedPreferences("nqv_browser", Context.MODE_PRIVATE)
                .getBoolean("dark_glass_enabled", false)
        ) Color.argb(28, 47, 62, 91) else Color.argb(28, 255, 255, 255)
        globalDownsampleFactor = 0.62f
        isClickable = true
        isFocusable = true
        clipChildren = false
        clipToPadding = false
    }

    override fun onInterceptTouchEvent(event: MotionEvent): Boolean = true

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if (event.actionMasked == MotionEvent.ACTION_DOWN) {
            android.util.Log.d("NQV-LiquidTouch", "TOUCH_DOWN|renderer=QWEA_AGSL")
        }
        val handled = super.dispatchTouchEvent(event)
        if (event.actionMasked == MotionEvent.ACTION_UP ||
            event.actionMasked == MotionEvent.ACTION_CANCEL
        ) {
            android.util.Log.d("NQV-LiquidTouch", "TOUCH_RELEASE|renderer=QWEA_AGSL")
        }
        return handled
    }

    override fun performClick(): Boolean {
        val performed = super.performClick()
        performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
        return performed
    }

    private fun dp(value: Float): Float =
        value * resources.displayMetrics.density
}

private class NqvFallbackTouchContainer(context: Context) : FrameLayout(context) {
    private val density = resources.displayMetrics.density
    private val halo = NqvTouchHaloDrawable(density)
    var usesStylerFallbackSurface: Boolean = true

    fun refreshGlassTheme() {
        if (usesStylerFallbackSurface) {
            background = NqvLiquidTouchStyler.fallbackSurface(context)
        }
    }
    private val scaleXSpring = SpringAnimation(this, DynamicAnimation.SCALE_X)
    private val scaleYSpring = SpringAnimation(this, DynamicAnimation.SCALE_Y)

    init {
        isClickable = true
        isFocusable = true
        clipChildren = false
        clipToPadding = false
        background = NqvLiquidTouchStyler.fallbackSurface(context)
        scaleXSpring.spring = SpringForce(1f)
            .setDampingRatio(0.72f)
            .setStiffness(520f)
        scaleYSpring.spring = SpringForce(1f)
            .setDampingRatio(0.72f)
            .setStiffness(520f)
    }

    override fun onInterceptTouchEvent(event: MotionEvent): Boolean = true

    override fun onTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                android.util.Log.d("NQV-LiquidTouch", "TOUCH_DOWN|renderer=spring_fallback")
                halo.onTouch(event)
                animateScale(0.95f)
                invalidate()
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                halo.onTouch(event)
                invalidate()
                return true
            }
            MotionEvent.ACTION_UP -> {
                android.util.Log.d("NQV-LiquidTouch", "TOUCH_RELEASE|renderer=spring_fallback")
                halo.onTouch(event)
                if (event.x >= 0f && event.x <= width && event.y >= 0f && event.y <= height) {
                    performClick()
                }
                animateScale(1f)
                return true
            }
            MotionEvent.ACTION_CANCEL -> {
                halo.onTouch(event)
                animateScale(1f)
                return true
            }
        }
        return true
    }

    private fun animateScale(target: Float) {
        val springX = SpringForce(target).setDampingRatio(0.72f).setStiffness(520f)
        val springY = SpringForce(target).setDampingRatio(0.72f).setStiffness(520f)
        scaleXSpring.spring = springX
        scaleYSpring.spring = springY
        scaleXSpring.animateToFinalPosition(target)
        scaleYSpring.animateToFinalPosition(target)
    }

    override fun dispatchDraw(canvas: Canvas) {
        super.dispatchDraw(canvas)
        halo.draw(canvas)
    }

    override fun performClick(): Boolean {
        val performed = super.performClick()
        performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
        return performed
    }

    private fun dp(value: Float): Float = value * density
}

/**
 * Small finger-following highlight/rim used by the API 29-32 fallback and
 * native controls that must retain their own drag/toggle gesture handling.
 */
private class NqvTouchHaloDrawable(private val density: Float) : Drawable() {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val boundsRect = RectF()
    private val clipPath = Path()
    private var touchX = 0f
    private var touchY = 0f
    private var strength = 0f
    private var fadeAnimator: android.animation.ValueAnimator? = null
    private val cornerRadius get() = 13f * density

    fun onTouch(event: MotionEvent) {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                fadeAnimator?.cancel()
                touchX = event.x
                touchY = event.y
                strength = 1f
                invalidateSelf()
            }
            MotionEvent.ACTION_MOVE -> {
                touchX = event.x
                touchY = event.y
                invalidateSelf()
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                fadeAnimator?.cancel()
                val start = strength
                fadeAnimator = android.animation.ValueAnimator.ofFloat(start, 0f).apply {
                    duration = 400L
                    interpolator = DecelerateInterpolator()
                    addUpdateListener {
                        strength = it.animatedValue as Float
                        invalidateSelf()
                    }
                    start()
                }
            }
        }
    }

    override fun onBoundsChange(bounds: android.graphics.Rect) {
        super.onBoundsChange(bounds)
        boundsRect.set(bounds)
        clipPath.reset()
        clipPath.addRoundRect(boundsRect, cornerRadius, cornerRadius, Path.Direction.CW)
    }

    override fun draw(canvas: Canvas) {
        if (strength <= 0.01f || boundsRect.isEmpty) return
        val save = canvas.save()
        canvas.clipPath(clipPath)

        val radius = max(boundsRect.width(), boundsRect.height()) * 0.92f
        paint.style = Paint.Style.FILL
        paint.shader = RadialGradient(
            touchX, touchY, radius,
            intArrayOf(
                withAlpha(Color.WHITE, (0.25f * strength).coerceIn(0f, 1f)),
                withAlpha(Color.rgb(196, 239, 220), 0.11f * strength),
                Color.TRANSPARENT
            ),
            floatArrayOf(0f, 0.48f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawRoundRect(boundsRect, cornerRadius, cornerRadius, paint)
        paint.shader = null

        val lensRadius = min(boundsRect.width(), boundsRect.height()) * 0.38f
        val lens = RectF(
            touchX - lensRadius,
            touchY - lensRadius * 0.72f,
            touchX + lensRadius,
            touchY + lensRadius * 0.72f
        )
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = max(1f, density * 1.1f)
        paint.color = withAlpha(Color.WHITE, 0.46f * strength)
        canvas.drawOval(lens, paint)
        paint.strokeWidth = max(1f, density * 0.55f)
        paint.color = withAlpha(Color.rgb(171, 226, 202), 0.30f * strength)
        canvas.drawArc(lens, 198f, 116f, false, paint)

        paint.style = Paint.Style.FILL
        paint.shader = RadialGradient(
            touchX - lensRadius * 0.26f,
            touchY - lensRadius * 0.30f,
            lensRadius * 0.62f,
            intArrayOf(withAlpha(Color.WHITE, 0.18f * strength), Color.TRANSPARENT),
            floatArrayOf(0f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawOval(lens, paint)
        paint.shader = null
        canvas.restoreToCount(save)
    }

    override fun setAlpha(alpha: Int) {
        strength = alpha / 255f
        invalidateSelf()
    }

    override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) {
        paint.colorFilter = colorFilter
        invalidateSelf()
    }

    @Deprecated("Drawable opacity is intentionally translucent")
    override fun getOpacity(): Int = android.graphics.PixelFormat.TRANSLUCENT

    private fun withAlpha(color: Int, amount: Float): Int =
        Color.argb(
            (Color.alpha(color) * amount.coerceIn(0f, 1f)).toInt(),
            Color.red(color),
            Color.green(color),
            Color.blue(color)
        )
}
