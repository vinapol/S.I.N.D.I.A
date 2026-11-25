"""XTTS-v2 — clone de voix local (référence WAV).

Patches :
  - torchaudio.load → soundfile (évite torchcodec/libnvrtc)
  - GPT2InferenceModel.forward → past_key_values None (transformers 5.x)
"""

from __future__ import annotations

import os
from pathlib import Path

_tts = None
_patched = False


def _patch_runtime() -> None:
    global _patched
    if _patched:
        return
    os.environ.setdefault("COQUI_TOS_AGREED", "1")

    import soundfile as sf
    import torch
    import torchaudio

    def _load_sf(
        uri,
        frame_offset=0,
        num_frames=-1,
        normalize=True,
        channels_first=True,
        format=None,
        buffer_size=4096,
        backend=None,
    ):
        data, sr = sf.read(uri, dtype="float32", always_2d=True)
        if num_frames > 0:
            data = data[frame_offset : frame_offset + num_frames]
        elif frame_offset:
            data = data[frame_offset:]
        return torch.from_numpy(data.T.copy()), sr

    torchaudio.load = _load_sf

    import TTS.tts.layers.xtts.gpt_inference as gi
    from transformers.modeling_outputs import CausalLMOutputWithCrossAttentions

    def _forward(
        self,
        input_ids=None,
        past_key_values=None,
        attention_mask=None,
        token_type_ids=None,
        position_ids=None,
        head_mask=None,
        inputs_embeds=None,
        encoder_hidden_states=None,
        encoder_attention_mask=None,
        labels=None,
        use_cache=None,
        output_attentions=None,
        output_hidden_states=None,
        return_dict=None,
        **kwargs,
    ):
        assert self.cached_prefix_emb is not None
        assert inputs_embeds is None
        assert labels is None
        return_dict = (
            return_dict if return_dict is not None else self.config.use_return_dict
        )
        prefix_len = self.cached_prefix_emb.shape[1]
        if input_ids.shape[1] != 1:
            gen_inputs = input_ids[:, prefix_len:]
            gen_emb = self.embeddings(gen_inputs)
            gen_emb = gen_emb + self.pos_embedding(gen_emb)
            if self.cached_prefix_emb.shape[0] != gen_emb.shape[0]:
                prefix_emb = self.cached_prefix_emb.repeat_interleave(
                    gen_emb.shape[0] // self.cached_prefix_emb.shape[0], 0
                )
            else:
                prefix_emb = self.cached_prefix_emb.to(gen_emb.dtype)
            emb = torch.cat([prefix_emb, gen_emb], dim=1)
        else:
            emb = self.embeddings(input_ids)
            if past_key_values is None:
                pos = 0
            elif hasattr(past_key_values, "get_seq_length"):
                pos = max(0, past_key_values.get_seq_length() - prefix_len)
            else:
                pos = max(0, past_key_values[0][0].shape[-2] - prefix_len)
            emb = emb + self.pos_embedding.get_fixed_embedding(pos, input_ids.device)
        transformer_outputs = self.transformer(
            inputs_embeds=emb,
            past_key_values=past_key_values,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids,
            position_ids=position_ids,
            head_mask=head_mask,
            encoder_hidden_states=encoder_hidden_states,
            encoder_attention_mask=encoder_attention_mask,
            use_cache=use_cache,
            output_attentions=output_attentions,
            output_hidden_states=output_hidden_states,
            return_dict=return_dict,
        )
        hidden_states = transformer_outputs[0]
        lm_logits = self.lm_head(hidden_states)
        if not return_dict:
            return (lm_logits,) + transformer_outputs[1:]
        return CausalLMOutputWithCrossAttentions(
            loss=None,
            logits=lm_logits,
            past_key_values=transformer_outputs.past_key_values,
            hidden_states=transformer_outputs.hidden_states,
            attentions=transformer_outputs.attentions,
            cross_attentions=transformer_outputs.cross_attentions,
        )

    gi.GPT2InferenceModel.forward = _forward
    _patched = True


def get_xtts():
    global _tts
    _patch_runtime()
    if _tts is None:
        from TTS.api import TTS

        _tts = TTS(
            "tts_models/multilingual/multi-dataset/xtts_v2",
            gpu=False,
            progress_bar=False,
        )
    return _tts


def synthesize_to_file(
    text: str,
    *,
    speaker_wav: str | Path,
    out_path: str | Path,
    language: str = "fr",
) -> Path:
    """Texte + WAV de référence → fichier WAV 24 kHz."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    get_xtts().tts_to_file(
        text=text,
        file_path=str(out),
        speaker_wav=str(speaker_wav),
        language=language,
        split_sentences=True,
    )
    return out
