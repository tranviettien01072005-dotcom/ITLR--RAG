"""Text vectorization helpers that keep the test split out of TF-IDF fitting."""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline


def fit_text_vectorizer(train_texts, test_texts, max_features=15000):
    """Fit vocabulary/IDF on train only; transform test with the frozen vectorizer."""
    vectorizer = TfidfVectorizer(max_features=max_features, use_idf=True, smooth_idf=True)
    x_train = vectorizer.fit_transform(train_texts)
    x_test = vectorizer.transform(test_texts)
    return vectorizer, x_train, x_test


def make_text_search(param_grid, cv=5):
    """Every validation fold gets its own vocabulary and IDF; refit uses all train rows."""
    pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=15000, use_idf=True, smooth_idf=True)),
        ("classifier", LogisticRegression(max_iter=1000, random_state=1)),
    ])
    parameters = {f"classifier__{name}": values for name, values in param_grid.items()}
    return GridSearchCV(pipeline, parameters, scoring="accuracy", cv=cv)
