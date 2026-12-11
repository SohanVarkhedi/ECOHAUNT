"""make train. Owner: Sohan. Fits baseline (median + gradient boosting), robust z stats, Isolation Forest,
CUSUM stats; writes data_engine/out/models/* and model_card.json (shape: contracts/fixtures/model_card.json)."""


def run() -> None:
    raise NotImplementedError("Sohan: implement make train")


if __name__ == "__main__":
    try:
        run()
    except NotImplementedError as e:
        print(f"[todo] {e}")
