import streamlit as st

page = st.navigation(
    [
        st.Page("views/home.py", title="現在時刻での予測", default=True),
        st.Page(
            "views/predict_at.py",
            title="時刻を指定しての予測",
            url_path="時刻指定予測",
        ),
    ]
)
st.set_page_config(page_title="mayスレッド落ち時刻予測")
page.run()
