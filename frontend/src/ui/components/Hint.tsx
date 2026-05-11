import React from "react";
export function Hint(props: {
    text: string;
    label?: string;
}) {
    const { text, label = "i" } = props;
    return (<span className="hintWrap">
      <button className="hintBubble" type="button" aria-label={text}>
        {label}
      </button>
      <span className="hintText" role="tooltip">
        {text}
      </span>
    </span>);
}
