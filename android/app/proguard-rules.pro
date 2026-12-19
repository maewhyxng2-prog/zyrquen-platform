# Preserve metadata used by Retrofit and Gson reflection.
-keepattributes Signature,InnerClasses,EnclosingMethod,RuntimeVisibleAnnotations,RuntimeVisibleParameterAnnotations,AnnotationDefault

# Gson maps Kotlin DTO fields by their declared JSON names. R8 must not rename
# these fields unless explicit @SerializedName annotations are added.
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.LoginRequest { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.LoginResponse { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.LogoutResponse { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.HealthResponse { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.UserResponse { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.WorkflowListResponse { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.InferenceRequest { <fields>; }
-keepclassmembers,allowoptimization class com.zyrquen.realitycheck.InferenceResponse { <fields>; }

# Preserve Gson-reflected DTO field names in the dedicated DTO package.
# Keep the DTO classes' fields stable even when R8 obfuscates their class names.
-keepclassmembers class com.zyrquen.realitycheck.dto.** {
    <fields>;
}
