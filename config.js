/* ============================================================
   사이트 설정 (Google 로그인을 켜려면 이 파일만 고치면 됩니다)
   ------------------------------------------------------------
   Supabase 무료 프로젝트 → Project Settings → API 에서 두 값을
   복사해 아래에 넣으세요.

     supabaseUrl     : https://<프로젝트-ref>.supabase.co
     supabaseAnonKey : anon(publishable) 공개 키 (비밀 키가 아닙니다)

   그리고 Supabase 대시보드에서
     1) Authentication → Providers → Google : Google Client ID / Secret 켜기
     2) Authentication → URL Configuration → Redirect URLs :
        지금 사이트 주소 (예: https://local-ai-chat.vercel.app) 추가
        (Supabase 가 알려 주는 Callback URL 은 Google Cloud Console 의
         승인된 리디렉션 URI 에 그대로 넣습니다.)

   비워 두면 "Google로 로그인" 버튼은 설정 전 안내만 보여 주며,
   대화는 로그인 없이 항상 이 브라우저(localStorage)에만 저장됩니다.
   ============================================================ */
window.LOCAL_AI_CHAT_CONFIG = {
  supabaseUrl: '',
  supabaseAnonKey: ''
};
