import streamlit as st
from streamlit.web import cli as stcli
import sys

if __name__ == '__main__':
    sys.argv = ["streamlit", "run", "app_streamlit.py"]
    sys.exit(stcli.main())