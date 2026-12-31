/* ============================================================
   사이트 설정 (Google 로그인을 켜려면 이 파일만 고치면 됩니다)
   ------------------------------------------------------------
   Supabase 프로젝트: local-ai-chat  (ref: cthdopxxgygcyhubmkjj)
     supabaseUrl     : https://cthdopxxgygcyhubmkjj.supabase.co
     supabaseAnonKey : publishable key — 브라우저에 공개해도 되는 키입니다.

   지금 상태: Supabase 프로젝트는 연결됐고, Google OAuth 클라이언트만
   아직 등록되지 않았습니다 (googleLoginReady: false).
   버튼을 눌러 "준비 중" 안내만 보여 주고, 대화는 로그인 없이
   항상 이 브라우저(localStorage)에만 저장됩니다.

   === Google 로그인 켜는 방법 (1~2분) ===
   1) Google Cloud Console (https://console.cloud.google.com/apis/credentials)
      에서 OAuth 2.0 클라이언트 ID (웹 애플리케이션) 를 만듭니다.
      · 승인된 리디렉션 URI:
        https://cthdopxxgygcyhubmkjj.supabase.co/auth/v1/callback
      ※ Google Cloud Console 에 접근 가능한 Google 계정이 필요합니다.
   2) Supabase 대시보드 → Authentication → Sign In / Providers → Google:
      · Client IDs      : 1)에서 받은 Client ID
      · Client Secret   : 1)에서 받은 Client Secret
      · Enable Sign in with Google 켜고 Save
   3) Supabase → Authentication → URL Configuration → Redirect URLs 에
        https://local-ai-chat-quabo14s-projects.vercel.app
      을 추가 (Site URL 도 같은 주소로 두면 좋아요)
   4) 이 파일의 googleLoginReady 를 true 로 바꾸고 GitHub 에 push 하면
      Vercel 이 자동 재배포하고, 버튼이 바로 동작합니다.

   ※ 다른 사이트에 이 앱을 셀프 호스팅해도 됩니다. 그때는 supabaseUrl /
     supabaseAnonKey 를 자기 Supabase 프로젝트 값으로 바꾸고
     Redirect URLs 에 자기 사이트 주소를 추가하세요.
   ============================================================ */
window.LOCAL_AI_CHAT_CONFIG = {
  supabaseUrl: 'https://cthdopxxgygcyhubmkjj.supabase.co',
  supabaseAnonKey: 'sb_publishable_XnHnOm7ZU495m19M43ND4g_2a1FKEBh',
  googleLoginReady: false
};
