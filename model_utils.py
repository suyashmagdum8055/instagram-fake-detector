import dill
import numpy as np
import os


class InstagramDetector:
    FEATURES = [
        'profile pic',
        'nums/length username',
        'fullname words',
        'nums/length fullname',
        'name==username',
        'description length',
        'external URL',
        'private',
        '#posts',
        '#followers',
        '#follows',
    ]

    def __init__(self):
        self.model = None
        self._load()

    def _load(self):
        base = os.path.dirname(os.path.abspath(__file__))
        paths = [
            os.path.join(base, 'models', 'fake_account_model.pkl'),
            os.path.join(base, 'fake_account_model.pkl'),
        ]
        for path in paths:
            if os.path.exists(path):
                try:
                    with open(path, 'rb') as f:
                        self.model = dill.load(f)
                    print(f"[Model] Loaded from {path}")
                    return
                except Exception as e:
                    print(f"[Model] Failed to load {path}: {e}")
        print("[Model] WARNING: Model not found.")

    @staticmethod
    def _digit_ratio(text):
        text = str(text) if text else ''
        return sum(c.isdigit() for c in text) / len(text) if text else 0.0

    def _build_features(self, data):
        username = str(data.get('username', ''))
        full_name = str(data.get('full_name', ''))
        bio = str(data.get('bio', ''))
        return np.array([[
            1 if data.get('has_profile_pic') else 0,
            self._digit_ratio(username),
            len(full_name.split()),
            self._digit_ratio(full_name),
            1 if full_name.lower() == username.lower() else 0,
            len(bio),
            1 if data.get('external_url') else 0,
            1 if data.get('is_private') else 0,
            int(data.get('posts', 0)),
            int(data.get('followers', 0)),
            int(data.get('following', 0)),
        ]], dtype=np.float32)

    def predict(self, data):
        if self.model is None:
            return {'prediction': 'Error', 'confidence': 0, 'is_fake': False,
                    'error': 'Model not loaded.'}
        try:
            features = self._build_features(data)
            raw = self.model.predict(features)[0]
            proba = self.model.predict_proba(features)[0]
            confidence = float(max(proba))
            return {
                'prediction': 'Fake' if raw == 1 else 'Real',
                'confidence': confidence,
                'is_fake': bool(raw == 1),
                'prob_real': float(proba[0]),
                'prob_fake': float(proba[1]),
                'features': {n: float(v) for n, v in zip(self.FEATURES, features[0])},
            }
        except Exception as e:
            return {'prediction': 'Error', 'confidence': 0, 'is_fake': False, 'error': str(e)}

    def analyze_profile(self, data):
        result = self.predict(data)
        if result.get('error'):
            return result

        red_flags, green_flags = [], []
        username = str(data.get('username', ''))
        full_name = str(data.get('full_name', ''))
        bio = str(data.get('bio', ''))
        followers = int(data.get('followers', 0))
        following = int(data.get('following', 0))
        posts = int(data.get('posts', 0))
        has_pic = bool(data.get('has_profile_pic'))
        external = bool(data.get('external_url'))

        # Red flags
        if not has_pic:
            red_flags.append({'type': 'critical', 'message': 'No profile picture',
                               'reason': 'Fake accounts frequently omit profile photos'})
        digit_r = self._digit_ratio(username)
        if digit_r > 0.3:
            red_flags.append({'type': 'high', 'message': 'Username contains many numbers',
                               'reason': f'{int(digit_r*100)}% of username is digits — common in bot accounts'})
        if full_name.lower() == username.lower() and full_name:
            red_flags.append({'type': 'medium', 'message': 'Full name equals username',
                               'reason': 'Bots often use the same value for name and username'})
        if len(bio) < 10:
            red_flags.append({'type': 'medium', 'message': 'Minimal or empty bio',
                               'reason': 'Fake accounts rarely invest in writing a bio'})
        if following > 0 and followers / following < 0.1 and followers < 50:
            red_flags.append({'type': 'high', 'message': 'Very low follower/following ratio',
                               'reason': f'{followers} followers vs {following} following'})
        if posts == 0 and followers > 0:
            red_flags.append({'type': 'medium', 'message': 'No posts but has followers',
                               'reason': 'Suspicious account with followers but zero content'})

        # Green flags
        if has_pic:
            green_flags.append({'type': 'good', 'message': 'Has a profile picture',
                                 'reason': 'Legitimate accounts almost always have photos'})
        if followers > 100:
            green_flags.append({'type': 'good', 'message': f'{followers:,} followers',
                                 'reason': 'A solid follower base suggests an established account'})
        if len(bio) > 50:
            green_flags.append({'type': 'good', 'message': 'Detailed bio',
                                 'reason': f'{len(bio)} character bio shows personal investment'})
        if external:
            green_flags.append({'type': 'good', 'message': 'External link present',
                                 'reason': 'Linking to other platforms adds credibility'})
        if posts > 20:
            green_flags.append({'type': 'good', 'message': f'{posts} posts',
                                 'reason': 'Active posting history indicates genuine engagement'})

        # Risk score
        if result['is_fake']:
            risk = result['confidence'] * 100 + min(len(red_flags) * 5, 20)
        else:
            risk = (1 - result['confidence']) * 100
            risk = max(0, risk - len(green_flags) * 3)
        risk = min(100, max(0, risk))

        if risk < 20: risk_level = 'Low'
        elif risk < 40: risk_level = 'Medium'
        elif risk < 70: risk_level = 'High'
        else: risk_level = 'Critical'

        recommendations = (
            ['This profile shows strong signs of being fake or automated',
             'Avoid sharing personal information with this account',
             'Consider blocking and reporting to Instagram',
             'Enable 2FA on your own account for extra safety']
            if result['is_fake'] else
            ['This profile appears authentic and legitimate',
             'No immediate security concerns detected',
             'Continue normal interactions with appropriate caution',
             'Always practice good online security habits']
        )

        return {
            **result,
            'red_flags': red_flags,
            'green_flags': green_flags,
            'recommendations': recommendations,
            'risk_score': round(risk, 1),
            'risk_level': risk_level,
        }


detector = InstagramDetector()
