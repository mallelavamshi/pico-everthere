package app.livingroom.memories.platform

import android.app.Application
import com.pico.spatial.ui.foundation.dsl.launch
import app.livingroom.memories.mainApp

class SpatialApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        instance = this
        launch(::mainApp)
    }

    companion object {
        lateinit var instance: SpatialApplication
            private set
    }
}
