# R8 rules for the release build (SEC-14).
# Chaquopy calls into Java/Kotlin by reflection from Python and loads its own runtime classes by name.
-keep class com.chaquo.python.** { *; }
-dontwarn com.chaquo.python.**
