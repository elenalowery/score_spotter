"""Documentation: Frequently asked questions."""
import streamlit as st

st.title("❓ Frequently asked questions")

FAQ = [
    (
        "How does ScoreSpotter evaluate scores?",
        "ScoreSpotter uses a statistical measure called deviation to compare a judge’s scores to other judges’ "
        "scores, to the final score, and, to measure consistency, to the judge’s own scores. ScoreSpotter also "
        "points out anomalies – scores where a judge’s usual deviation is different from the averages.\n\n"
        "High deviation does not necessarily mean that the score is incorrect or biased, it just means that the "
        "scores should be reviewed for potential issues.\n\n"
        "ScoreSpotter does not hardcode “acceptable and non-acceptable deviation”. It provides defaults on the "
        "**Deviations** page, which can be changed by the evaluator.",
    ),
    (
        "Which scores does ScoreSpotter evaluate?",
        "ScoreSpotter evaluates Execution (E) scores in international gymnastics and USA gymnastics, "
        "both on a scale of 1.0–10.0.",
    ),
    (
        "Can ScoreSpotter rank judges?",
        "No. The goal of ScoreSpotter is not to rank judges but to provide an audit trail for scores. "
        "ScoreSpotter flags unusual scores, such as scores with high deviation or potentially biased scores "
        "for the judge’s own country. ScoreSpotter does not make the decisions, it presents the data that can "
        "be used to make decisions.\n\n"
        "The home country bias section of the application allows for human overwrite of the result "
        "for the final report.",
    ),
    (
        "The judge report looks too simple. Shouldn’t we gather more statistics to evaluate judges?",
        "Judges are not competing with each other when they judge competitions, and detailed statistical "
        "analysis of each judge as well as the group of judges is not needed. The analysis is designed for "
        "the purpose of audit by experts in gymnastics, not in statistics.",
    ),
    (
        "Can we use a control score for evaluating results?",
        "This capability will be implemented in the future.",
    ),
    (
        "Is ScoreSpotter free?",
        "Yes, you can download and use it for free. It’s also open source, so you can modify the code "
        "for your requirements.",
    ),
    (
        "How can I use ScoreSpotter?",
        "You can use the hosted version on the Web or download and run a copy.",
    ),
    (
        "How can I load my competition data into ScoreSpotter?",
        "See the **Import Data** section of the application (**Manage competition data**).\n\n"
        "Data must be imported in the specified format, in other words, all required columns must be "
        "populated. If you do not have all values, such as unique fields, you can use various AI assistants "
        "to generate this data.",
    ),
    (
        "Does ScoreSpotter store my data?",
        "The hosted ScoreSpotter does not store data after your session. After reviewing the analysis, "
        "you can generate and download reports.",
    ),
]

for question, answer in FAQ:
    with st.expander(question):
        st.markdown(answer)
