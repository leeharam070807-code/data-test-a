import os
import pandas as pd
import numpy as np
import streamlit as st
from dotenv import load_dotenv
from google import genai

# 1. API 키 로드 및 클라이언트 설정
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")

if not api_key and "GEMINI_API_KEY" in st.secrets:
    api_key = st.secrets["GEMINI_API_KEY"]

if not api_key:
    st.error("⚠️ API 키를 찾을 수 없습니다. .env 파일이나 Streamlit Secrets에 GEMINI_API_KEY를 설정해주세요.")
    st.stop()

client = genai.Client(api_key=api_key)

# 2. Streamlit UI 설정
st.set_page_config(page_title="지하수위 분석 전문가 시스템", layout="wide")
st.title("🌊 지하수위 & 강수량 데이터 대시보드 및 AI 전문가 진단")

# 3. 파일 업로드 (기능 1)
uploaded_file = st.file_uploader("📂 '실습데이터-수위.xlsx' 파일을 업로드하세요", type=["xlsx", "xls"])

if uploaded_file is not None:
    try:
        # 모든 시트 로드
        excel_sheets = pd.read_excel(uploaded_file, sheet_name=None)
        sheet_names = list(excel_sheets.keys())
        
        # 시트 선택
        selected_sheet = st.sidebar.selectbox("분석할 시트 선택", sheet_names)
        df = excel_sheets[selected_sheet].copy()

        st.subheader(f"📌 데이터 미리보기 ({selected_sheet})")
        st.dataframe(df.head(), use_container_width=True)

        # 컬럼 자동 감지 및 매핑
        cols = df.columns.tolist()
        
        st.sidebar.markdown("---")
        st.sidebar.subheader("⚙️ 컬럼 매핑 설정")
        col_date = st.sidebar.selectbox("날짜 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['날짜', '일자', 'Date', '년'])), 0))
        col_well = st.sidebar.selectbox("관정 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['관정', '지점', 'ID', '명'])), 0))
        col_alt = st.sidebar.selectbox("고도구간 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['고도', '표고', '구간'])), 0))
        col_basin = st.sidebar.selectbox("대유역 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['유역', '지역', '구역'])), 0))
        col_level = st.sidebar.selectbox("지하수위 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['수위', '지하수'])), 0))
        col_rain = st.sidebar.selectbox("강수량 컬럼", cols, index=next((i for i, c in enumerate(cols) if any(k in c for k in ['강수', '비', 'Rain'])), 0))

        # 전처리: 날짜 파싱 및 연/월/건우기 생성
        df_date_parsed = pd.to_datetime(df[col_date], errors='coerce')
        
        # 날짜 타입 변환 성공 여부에 따른 파싱
        if df_date_parsed.notna().sum() > 0:
            df['연도'] = df_date_parsed.dt.year
            df['월'] = df_date_parsed.dt.month
            date_min_str = str(df_date_parsed.min().strftime('%Y-%m-%d'))
            date_max_str = str(df_date_parsed.max().strftime('%Y-%m-%d'))
        else:
            # 단순 수치나 연도로 되어 있을 경우
            df['연도'] = pd.to_numeric(df[col_date], errors='coerce').fillna(0).astype(int)
            df['월'] = 1  # 기본값 설정
            date_min_str = str(df[col_date].min())
            date_max_str = str(df[col_date].max())

        df['건우기'] = df['월'].apply(lambda x: '우기' if 4 <= x <= 10 else '건기')

        # 수치형 변환
        df[col_level] = pd.to_numeric(df[col_level], errors='coerce')
        df[col_rain] = pd.to_numeric(df[col_rain], errors='coerce')

        # ----------------------------------------------------
        # 기능 2: 기술통계자료 보여주기
        # ----------------------------------------------------
        st.markdown("---")
        st.header("📊 2. 기술통계 분석")

        tab1, tab2, tab3 = st.tabs(["📌 관정별", "⛰️ 고도구간별", "🏞️ 대유역별"])

        # (1) 관정별 기술통계
        with tab1:
            st.subheader("관정별 기술통계")
            stats_well = df.groupby(col_well)[[col_level, col_rain]].agg(['count', 'mean', 'std', 'min', 'max']).round(2)
            st.dataframe(stats_well, use_container_width=True)

        # Helper 함수: 고유 라디오 버튼 키 생성
        def render_grouped_stats(group_col, title):
            st.subheader(f"{title} 기술통계")
            period_option = st.radio(
                f"{title} 집계 기준 선택",
                ["전체기간", "연도별", "월별", "건우기별"],
                key=f"radio_{title}_{group_col}"
            )
            
            if period_option == "전체기간":
                group_keys = [group_col]
            elif period_option == "연도별":
                group_keys = [group_col, '연도']
            elif period_option == "월별":
                group_keys = [group_col, '월']
            else: # 건우기별
                group_keys = [group_col, '건우기']

            res = df.groupby(group_keys)[[col_level, col_rain]].agg(['mean', 'std', 'min', 'max']).round(2)
            st.dataframe(res, use_container_width=True)
            return res

        # (2) 고도구간별 기술통계
        with tab2:
            stats_alt = render_grouped_stats(col_alt, "고도구간별")

        # (3) 대유역별 기술통계
        with tab3:
            stats_basin = render_grouped_stats(col_basin, "대유역별")


        # ----------------------------------------------------
        # 기능 3: 시각화 그래프 보여주기
        # ----------------------------------------------------
        st.markdown("---")
        st.header("📈 3. 지하수위 & 강수량 그래프")

        fig_col1, fig_col2 = st.columns(2)

        with fig_col1:
            st.subheader("관정별 연평균 지하수위 및 강수량")
            
            wells = sorted([x for x in df[col_well].dropna().unique()])
            if wells:
                selected_well = st.selectbox("관정 선택", wells)
                w_data = df[df[col_well] == selected_well].groupby('연도')[[col_level, col_rain]].mean().reset_index()

                st.write("🔹 **연평균 지하수위(m) 추이**")
                st.line_chart(w_data.set_index('연도')[[col_level]])

                st.write("🔹 **연평균 강수량(mm) 추이**")
                st.bar_chart(w_data.set_index('연도')[[col_rain]])
            else:
                st.warning("관정 데이터가 없습니다. 사이드바 컬럼 매핑을 확인하세요.")

        with fig_col2:
            st.subheader("대유역별 월평균 지하수위 및 강수량")
            
            basins = sorted([x for x in df[col_basin].dropna().unique()])
            if basins:
                selected_basin = st.selectbox("대유역 선택", basins)
                b_data = df[df[col_basin] == selected_basin].groupby('월')[[col_level, col_rain]].mean().reset_index()

                st.write("🔹 **월평균 지하수위(m) 추이**")
                st.line_chart(b_data.set_index('월')[[col_level]])

                st.write("🔹 **월평균 강수량(mm) 추이**")
                st.bar_chart(b_data.set_index('월')[[col_rain]])
            else:
                st.warning("대유역 데이터가 없습니다. 사이드바 컬럼 매핑을 확인하세요.")


        # ----------------------------------------------------
        # 기능 4: Gemini AI 전문가 진단
        # ----------------------------------------------------
        st.markdown("---")
        st.header("🤖 4. Gemini AI 수문학 전문가 진단")

        if st.button("🚀 AI 전문가 분석 보고서 생성", type="primary"):
            with st.spinner("Gemini가 수문 데이터 및 통계 자료를 종합 진단 중입니다..."):
                
                # 안전한 프롬프트 데이터 구성
                data_summary_for_ai = f"""
[기본 정보]
- 총 레코드 수: {len(df)}행
- 관정 목록: {df[col_well].unique().tolist()}
- 고도구간 목록: {df[col_alt].unique().tolist()}
- 대유역 목록: {df[col_basin].unique().tolist()}
- 분석 기간: {date_min_str} ~ {date_max_str}

[1. 관정별 요약 통계]
{stats_well.to_string()}

[2. 대유역별 건우기 수위/강수량]
{df.groupby([col_basin, '건우기'])[[col_level, col_rain]].mean().round(2).to_string()}

[3. 고도구간별 평균 수위/강수량]
{df.groupby(col_alt)[[col_level, col_rain]].mean().round(2).to_string()}
"""

                prompt = f"""
너는 수문학(Hydrology) 및 지하수 자원 관리 전문가야.
아래에 제공된 '지하수위 및 강수량 관측 데이터 요약'을 분석하여 전문적인 데이터 진단 보고서를 작성해줘.

### 📋 보고서 작성 가이드라인:
1. **가독성 높이기**: 마크다운 제목(#, ##, ###), Bullet Point(•), 강조(굵은 글씨)를 사용하여 깔끔하게 정리해라.
2. **반드시 포함할 섹션**:
   - **1. 종합 수문 현황 평가**: 강수량과 지하수위 간의 전반적인 반응성 및 지연 효과(Lag time) 분석.
   - **2. 공간적 특성 진단 (고도 및 대유역별)**: 고도구간 및 대유역별 지하수위 변동 패턴의 차이점 및 원인 분석.
   - **3. 계절성 및 건우기 영향 평가**: 건기/우기에 따른 수위 변동 폭 및 가뭄/고갈 위험도 평가.
   - **4. 관정 및 지하수 자원 관리 제언**: 이상 수위 관정, 지속 가능한 지하수 이용 및 모니터링을 위한 전략적 제안.

---
### 📂 수문 데이터 요약 정보:
{data_summary_for_ai}
"""

                # Gemini 3.6 Flash 호출
                response = client.models.generate_content(
                    model="gemini-3.6-flash",
                    contents=prompt,
                )

                st.subheader("📑 Gemini 수문학 전문가 종합 진단 보고서")
                with st.container(border=True):
                    st.markdown(response.text)

    except Exception as e:
        st.error(f"데이터를 처리하거나 분석하는 도중 오류가 발생했습니다: {e}")