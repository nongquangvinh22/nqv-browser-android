package vn.nongquangvinh.nqvbrowser

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.ExistingWorkPolicy
import androidx.work.Worker
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Refreshes the native WebView filter subscriptions once per day.
 * WorkManager waits for a network connection; previously installed rules remain
 * in the library's on-device store and continue to work while offline.
 */
class NativeAdBlockRefreshWorker(
    appContext: Context,
    params: WorkerParameters
) : Worker(appContext, params) {

    override fun doWork(): Result {
        return if (NativeAdBlockManager.refreshFromWorker(applicationContext)) {
            Result.success()
        } else {
            Result.retry()
        }
    }

    companion object {
        private const val UNIQUE_WORK_NAME = "nqv-native-adblock-daily-refresh"

        fun schedule(context: Context) {
            val wm = WorkManager.getInstance(context.applicationContext)
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()

            if (!NativeAdBlockManager.hasCachedRules(context)) {
                val initial = OneTimeWorkRequestBuilder<NativeAdBlockRefreshWorker>()
                    .setConstraints(constraints)
                    .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.MINUTES)
                    .build()
                wm.enqueueUniqueWork("$UNIQUE_WORK_NAME-initial", ExistingWorkPolicy.KEEP, initial)
            }

            val periodic = PeriodicWorkRequestBuilder<NativeAdBlockRefreshWorker>(
                24, TimeUnit.HOURS
            )
                .setConstraints(constraints)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.MINUTES)
                .build()
            wm.enqueueUniquePeriodicWork(UNIQUE_WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, periodic)
        }
    }
}
