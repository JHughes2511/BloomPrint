/**
 * bloomprint.org/shop — public, like the questionnaire: registered in all
 * three navigators so the same address works signed out, as a coach, or as
 * a player. A placeholder until the shop itself is built.
 */
import React from 'react';
import { View, Text } from 'react-native';
import { useTranslation } from 'react-i18next';
import { useTheme } from '../theme/ThemeProvider';
import { fonts } from '../theme/typography';
import { ScreenBackground } from '../theme/components';
import PageContainer from '../responsive/PageContainer';
import { topPad } from '../responsive/screenPadding';

export default function ShopScreen() {
  const { t } = useTheme();
  const { t: tr } = useTranslation();
  return (
    <ScreenBackground>
      <PageContainer>
        <View style={{ paddingTop: topPad(56), paddingHorizontal: 20, alignItems: 'center', gap: 10 }}>
          <Text style={{ color: t.ink, fontSize: 28, fontFamily: fonts[900] }}>{tr('shop.title')}</Text>
          <Text style={{ color: t.muted, fontSize: 15 }}>{tr('shop.soon')}</Text>
        </View>
      </PageContainer>
    </ScreenBackground>
  );
}
